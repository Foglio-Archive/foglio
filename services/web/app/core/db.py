from collections.abc import Iterator

from sqlalchemy import Engine, MetaData, create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings

# Named constraints keep future SQLite batch migrations able to address them.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

BUSY_TIMEOUT_MS = 5000
IMMEDIATE_OPTION = "foglio_begin_immediate"


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def create_db_engine(url: str, **kwargs) -> Engine:
    """Engine for the app, Alembic and tests: every SQLite connection gets the same PRAGMAs."""
    # Keep bound values (password hashes, token hashes, OTP MACs) out of exception text/logs.
    kwargs.setdefault("hide_parameters", True)
    engine = create_engine(url, **kwargs)
    if engine.dialect.name != "sqlite":
        return engine

    is_file_db = engine.url.database not in (None, "", ":memory:")

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_conn, _record) -> None:
        # Take BEGIN away from the sqlite3 driver (it skips BEGIN for DDL/SELECT),
        # so PRAGMAs below run outside a transaction and DDL is transactional.
        dbapi_conn.isolation_level = None
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        if is_file_db:
            cur.execute("PRAGMA journal_mode=WAL")
        cur.close()

    @event.listens_for(engine, "begin")
    def _on_begin(conn) -> None:
        # One BEGIN per transaction; IMMEDIATE takes the write lock up front (see begin_immediate).
        immediate = conn.get_execution_options().get(IMMEDIATE_OPTION, False)
        conn.exec_driver_sql("BEGIN IMMEDIATE" if immediate else "BEGIN")

    return engine


engine = create_db_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def begin_immediate(session: Session) -> None:
    """Start the session's next transaction with BEGIN IMMEDIATE (write lock before reads).

    Concurrent writers then queue on busy_timeout instead of racing on stale reads.
    An open read transaction is rolled back (never committed), so nothing staged before
    this call can be written by accident; pending ORM changes are a bug and raise.
    Loaded objects are expired and reload inside the new transaction.
    """
    if session.new or session.dirty or session.deleted:
        raise RuntimeError("begin_immediate() called with pending changes")
    if session.in_transaction():
        session.rollback()
    for attempt in range(settings.db_busy_retries + 1):
        try:
            session.connection(execution_options={IMMEDIATE_OPTION: True})
            return
        except OperationalError as exc:
            session.rollback()
            if not is_busy(exc) or attempt == settings.db_busy_retries:
                raise


def is_busy(exc: OperationalError) -> bool:
    msg = str(exc.orig).lower()
    return "locked" in msg or "busy" in msg


def get_session() -> Iterator[Session]:
    """Request-scoped session (FastAPI dependency): rollback on error, always closed."""
    session = SessionLocal()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
