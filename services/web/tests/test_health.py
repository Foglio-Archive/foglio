from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.api import health
from app.main import app

client = TestClient(app)


def test_live() -> None:
    res = client.get("/api/health/live")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_ready_checks_database() -> None:
    res = client.get("/api/health/ready")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "database": "ok"}


def test_ready_returns_503_when_database_fails(monkeypatch) -> None:
    class BrokenEngine:
        def connect(self):
            raise OperationalError("SELECT 1", {}, Exception("down"))

    monkeypatch.setattr(health, "engine", BrokenEngine())
    res = client.get("/api/health/ready")
    assert res.status_code == 503
    assert res.json()["status"] == "unavailable"
