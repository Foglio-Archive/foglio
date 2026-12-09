import atexit
import os
import shutil
import tempfile
from pathlib import Path

# Isolated file DB for the app engine; must be set before app modules are imported.
_TMP = Path(tempfile.mkdtemp(prefix="foglio-test-"))
atexit.register(shutil.rmtree, _TMP, ignore_errors=True)
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP / 'app.db').as_posix()}"
os.environ["APP_ENV"] = "test"

import pytest  # noqa: E402
from alembic import command  # noqa: E402

from app.core.db import create_db_engine  # noqa: E402
from app.core.migrations import alembic_config  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def app_db() -> None:
    """Migrate the app engine's test DB once (the API under test reads it)."""
    command.upgrade(alembic_config(), "head")


@pytest.fixture
def db_url(tmp_path: Path) -> str:
    """A fresh, empty file DB per test."""
    return f"sqlite:///{(tmp_path / 'test.db').as_posix()}"


@pytest.fixture
def migrated_engine(db_url: str):
    command.upgrade(alembic_config(db_url), "head")
    engine = create_db_engine(db_url)
    yield engine
    engine.dispose()


# --- FGL-04 auth fixtures -------------------------------------------------------------------
import uuid  # noqa: E402
from datetime import UTC, datetime, timedelta  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app.core import clock as clock_module  # noqa: E402
from app.core.security import limiter  # noqa: E402
from app.main import app  # noqa: E402
from app.services.mail import MockMailSender, get_mail_sender  # noqa: E402

ORIGIN = {"Origin": "http://localhost:3000"}


class FakeClock:
    def __init__(self) -> None:
        self.t = datetime(2026, 12, 10, 3, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.t

    def advance(self, **delta: float) -> None:
        self.t += timedelta(**delta)


@pytest.fixture(autouse=True)
def clock(monkeypatch) -> FakeClock:
    fake = FakeClock()
    monkeypatch.setattr(clock_module, "now", fake)
    limiter.reset()
    return fake


@pytest.fixture
def mail() -> MockMailSender:
    sender = MockMailSender()
    app.dependency_overrides[get_mail_sender] = lambda: sender
    yield sender
    app.dependency_overrides.pop(get_mail_sender, None)


def new_client(**kwargs) -> TestClient:
    return TestClient(app, headers=ORIGIN, **kwargs)


@pytest.fixture
def client() -> TestClient:
    return new_client()


def unique_email() -> str:
    return f"user-{uuid.uuid4().hex[:12]}@example.com"


def send_code(client: TestClient, mail: MockMailSender, email: str) -> tuple[str, str]:
    res = client.post("/api/auth/otp/send", json={"email": email})
    assert res.status_code == 200, res.text
    return res.json()["challenge_id"], mail.sent[-1][1]


def get_proof(client: TestClient, mail: MockMailSender, email: str) -> str:
    challenge_id, code = send_code(client, mail, email)
    res = client.post(
        "/api/auth/otp/verify", json={"email": email, "challenge_id": challenge_id, "code": code}
    )
    assert res.status_code == 200, res.text
    return res.json()["email_proof"]


PASSWORD = "correct-horse-1"


def register(client: TestClient, mail: MockMailSender, email: str | None = None) -> dict:
    email = email or unique_email()
    proof = get_proof(client, mail, email)
    res = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "email_proof": proof,
            "nickname": "테스터",
            "password": PASSWORD,
            "password_confirm": PASSWORD,
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def onboard(client: TestClient, providers=("netflix",), genres=(28,)) -> dict:
    res = client.post(
        "/api/me/onboarding/complete",
        json={"provider_codes": list(providers), "genre_ids": list(genres)},
    )
    assert res.status_code == 200, res.text
    return res.json()
