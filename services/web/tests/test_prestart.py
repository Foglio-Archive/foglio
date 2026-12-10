from alembic.runtime.migration import MigrationContext

from app import prestart
from app.core import config
from app.core.db import create_db_engine


def test_prestart_migrates_and_seeds_fresh_db(monkeypatch, db_url) -> None:
    engine = create_db_engine(db_url)
    monkeypatch.setattr(config.settings, "database_url", db_url)  # read by migrations/env.py
    monkeypatch.setattr(prestart, "engine", engine)

    assert prestart.main() == 0
    with engine.connect() as conn:
        assert MigrationContext.configure(conn).get_current_revision() == "0001"
    engine.dispose()


def test_prestart_fails_without_writable_storage(monkeypatch, tmp_path) -> None:
    missing = (tmp_path / "missing" / "foglio.db").as_posix()
    monkeypatch.setattr(config.settings, "database_url", f"sqlite:///{missing}")
    assert prestart.main() == 1  # non-zero: `&& exec uvicorn` never runs


def test_prestart_fails_when_seed_missing(monkeypatch, migrated_engine, db_url) -> None:
    with migrated_engine.begin() as conn:
        conn.exec_driver_sql("DELETE FROM providers")
    monkeypatch.setattr(config.settings, "database_url", db_url)
    monkeypatch.setattr(prestart, "engine", migrated_engine)
    assert prestart.main() == 1
