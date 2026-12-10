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
# No wall-clock batch runs during tests; scheduler tests start it explicitly.
os.environ["NOTIFICATION_SCHEDULER_ENABLED"] = "false"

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


# --- FGL-05 TMDB fixtures -------------------------------------------------------------------
import json  # noqa: E402
from types import SimpleNamespace  # noqa: E402

from app.clients.tmdb import BASE_URL, tmdb  # noqa: E402
from app.core.cache import cache  # noqa: E402

TMDB_TOKEN = "test-tmdb-token-do-not-log-123"
IMAGE_CONFIG = {
    "images": {
        "secure_base_url": "https://image.tmdb.org/t/p/",
        "poster_sizes": ["w92", "w342", "original"],
        "backdrop_sizes": ["w300", "w780", "original"],
        "profile_sizes": ["w45", "w185", "original"],
        "logo_sizes": ["w45", "w92", "original"],
    }
}


class FakeTmdbHttp:
    """Stands in for urllib3.PoolManager. A route's responses are used in order; the last
    one repeats. A response is a dict (200 JSON), (status, body[, headers]), an exception
    to raise, or a callable(params) returning one of those."""

    def __init__(self) -> None:
        self.routes: dict[str, list] = {"/configuration": [IMAGE_CONFIG]}
        self.calls: list[tuple[str, dict, dict]] = []

    def route(self, path: str, *responses) -> None:
        self.routes[path] = list(responses)

    def count(self, path: str) -> int:
        return sum(1 for p, _, _ in self.calls if p == path)

    def params(self, path: str) -> list[dict]:
        return [f for p, f, _ in self.calls if p == path]

    def request(self, method, url, fields=None, headers=None, **_):
        path = url.removeprefix(BASE_URL)
        self.calls.append((path, dict(fields or {}), dict(headers or {})))
        queue = self.routes.get(path)
        if not queue:
            return SimpleNamespace(status=404, data=b'{"status_code":34}', headers={})
        res = queue.pop(0) if len(queue) > 1 else queue[0]
        if callable(res):
            res = res(dict(fields or {}))
        if isinstance(res, Exception):
            raise res
        if isinstance(res, dict):
            res = (200, res)
        status, body, *rest = res
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        return SimpleNamespace(status=status, data=data, headers=rest[0] if rest else {})

    def clear(self) -> None:
        pass


@pytest.fixture
def fake_tmdb(monkeypatch) -> FakeTmdbHttp:
    fake = FakeTmdbHttp()
    monkeypatch.setattr(tmdb, "_http", fake)
    monkeypatch.setattr(tmdb, "_token", TMDB_TOKEN)
    monkeypatch.setattr(tmdb, "_sleep", lambda s: fake.calls.append(("sleep", {"s": s}, {})))
    cache.clear()
    yield fake
    cache.clear()


def onboarded_client(mail: MockMailSender, providers=("netflix",), genres=(28,)) -> TestClient:
    client = new_client()
    register(client, mail)
    onboard(client, providers, genres)
    return client


def tmdb_movie(movie_id: int, **over) -> dict:
    raw = {
        "id": movie_id,
        "title": f"영화 {movie_id}",
        "original_title": f"Movie {movie_id}",
        "overview": f"영화 {movie_id}의 줄거리",
        "release_date": "2014-11-05",
        "poster_path": f"/p{movie_id}.jpg",
        "backdrop_path": f"/b{movie_id}.jpg",
        "genre_ids": [878, 18],
        "vote_average": 8.6,
        "vote_count": 1000,
        "popularity": float(movie_id),
        "adult": False,
    }
    return raw | over


def tmdb_page(movies: list[dict], page: int = 1, total_results: int | None = None) -> dict:
    total = len(movies) if total_results is None else total_results
    return {
        "page": page,
        "results": movies,
        "total_results": total,
        "total_pages": max(1, -(-total // 20)),
    }
