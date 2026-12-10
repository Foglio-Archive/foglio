import pytest
from sqlalchemy import select, text

from app.core.db import create_db_engine, engine, get_session
from app.models import User

NOW = "2026-12-10T00:00:00Z"


def pragmas(eng) -> tuple:
    with eng.connect() as conn:
        return tuple(
            conn.exec_driver_sql(f"PRAGMA {name}").scalar()
            for name in ("foreign_keys", "busy_timeout", "journal_mode")
        )


def test_file_db_pragmas(db_url) -> None:
    eng = create_db_engine(db_url)
    assert pragmas(eng) == (1, 5000, "wal")
    eng.dispose()


def test_memory_db_pragmas() -> None:
    eng = create_db_engine("sqlite://")
    assert pragmas(eng) == (1, 5000, "memory")  # WAL is file-only
    eng.dispose()


def test_app_engine_pragmas() -> None:
    assert pragmas(engine) == (1, 5000, "wal")


def test_get_session_rolls_back_and_closes_on_error() -> None:
    gen = get_session()
    session = next(gen)
    session.add(
        User(
            id="rollback-user",
            email="rollback@example.com",
            password_hash="x",
            nickname="nick",
            created_at=NOW,
            updated_at=NOW,
        )
    )
    session.flush()
    with pytest.raises(RuntimeError):
        gen.throw(RuntimeError("request failed"))

    assert not session.in_transaction()
    with engine.connect() as conn:
        assert conn.scalar(select(User.id).where(User.id == "rollback-user")) is None
        assert conn.scalar(text("SELECT count(*) FROM users")) == 0
