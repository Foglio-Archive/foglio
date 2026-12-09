from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.api import health
from app.core.db import create_db_engine
from app.main import app

client = TestClient(app)


def test_live() -> None:
    res = client.get("/api/health/live")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_ready_when_migrated() -> None:
    res = client.get("/api/health/ready")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "database": "ok", "migration": "ok"}


def test_ready_503_when_migration_pending(monkeypatch, db_url) -> None:
    empty = create_db_engine(db_url)  # reachable DB, no alembic_version
    monkeypatch.setattr(health, "engine", empty)
    res = client.get("/api/health/ready")
    empty.dispose()
    assert res.status_code == 503
    assert res.json() == {"status": "unavailable", "database": "ok", "migration": "pending"}


def test_ready_503_when_database_fails(monkeypatch) -> None:
    class BrokenEngine:
        def connect(self):
            raise OperationalError("SELECT 1", {}, Exception("down"))

    monkeypatch.setattr(health, "engine", BrokenEngine())
    res = client.get("/api/health/ready")
    assert res.status_code == 503
    assert res.json() == {"status": "unavailable", "database": "error"}
