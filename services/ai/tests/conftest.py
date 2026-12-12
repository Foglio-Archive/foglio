"""Fakes for Web and Bedrock: no AWS, TMDB or Web process is needed by any test."""

import copy
import itertools
import json
import os
import threading
import time

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api import chat as chat_api
from app.clients import bedrock
from app.clients import web as web_module
from app.clients.web import WebError
from app.core.limits import ChatLimiter
from app.main import app

ORIGIN = "http://localhost:3000"
SESSION = "sess-abc"
_ids = itertools.count(1)


@pytest.fixture(autouse=True)
def _isolated_aws_env(monkeypatch):
    # 개발자 PC의 ~/.aws 프로필과 IMDS를 읽지 않게 막아 어느 환경에서나 결과를 같게 한다.
    monkeypatch.setenv("AWS_CONFIG_FILE", os.devnull)
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", os.devnull)
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.delenv("AWS_SESSION_TOKEN", raising=False)


def summary(movie_id: int, *, genres=(878,), watched=False, title=None) -> dict:
    return {
        "id": movie_id, "title": title or f"영화 {movie_id}", "original_title": f"m{movie_id}",
        "release_date": "2014-11-06", "release_year": 2014,
        "poster_url": f"https://image.tmdb.org/t/p/w342/p{movie_id}.jpg", "backdrop_url": None,
        "genre_ids": list(genres), "rating": 4.2, "vote_count": 500, "popularity": 10.0,
        "watched": watched, "bookmarked": False, "personal_rating": None,
    }  # fmt: skip


def candidate(movie_id: int, *, recommendable=True, overview="한국어 줄거리", **kw) -> dict:
    return {"movie": summary(movie_id, **kw), "overview": overview, "recommendable": recommendable}


def offer(code, name, types=("flatrate",), subscribed=False, provider_id=None) -> dict:
    return {"provider_id": provider_id or abs(hash(name)) % 1000, "code": code, "name": name,
            "logo_url": None, "types": list(types), "subscribed": subscribed}  # fmt: skip


NETFLIX = offer("netflix", "넷플릭스", subscribed=True, provider_id=8)
DISNEY = offer("disney_plus", "디즈니+", provider_id=337)
WAVVE_RENT = offer("wavve", "웨이브", types=("rent", "buy"), provider_id=356)


def facts(movie_id: int, *, recommendable=True, **kw) -> dict:
    movie = summary(movie_id, **kw) | {
        "overview": "우주로 떠나는 이야기", "runtime_minutes": 169,
        "genres": [{"id": 878, "name": "SF"}], "kr_release_date": "2014-11-06",
        "certification": "12", "directors": [{"id": 525, "name": "크리스토퍼 놀란",
        "original_name": None, "profile_url": None, "roles": ["Director"]}],
        "cast": [{"id": 10, "name": "매튜 맥커너히", "original_name": None, "profile_url": None,
                  "roles": ["Cooper"]}],
        "providers": [], "providers_status": "empty", "trailer": None,
        "trailer_status": "empty", "release_status": "available",
    }  # fmt: skip
    return {"action": "detail", "movie": movie, "recommendable": recommendable}


class FakeWeb:
    """Web internal API by session cookie; records every call."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.users = {SESSION: {"user_id": "user-a", "onboarding_completed": True}}
        self.contexts = {SESSION: context(["netflix"])}
        # action -> items (page 1 only) or {page: items}
        self.lists: dict[str, list[dict] | dict[int, list[dict]]] = {
            "search": [],
            "discover": [],
            "person": [],
        }
        self.person: dict | None = {
            "id": 500,
            "name": "톰 크루즈",
            "known_for_department": "Acting",
        }
        self.details: dict[int, dict] = {}
        self.offers: dict[int, dict] = {}
        self.upcoming = {"action": "upcoming", "items": [], "truncated": False}
        # "action", "action:page" or "action:movie_id" -> error raised for that call
        self.fail: dict[str, WebError] = {}
        self.delay: dict[str, float] = {}  # action -> seconds the call blocks
        self.gates: dict[str, threading.Event] = {}  # action -> call blocks until set

    def _check(self, kind: str, session: str, key: str | None = None) -> None:
        time.sleep(self.delay.get(kind, 0))
        if kind in self.gates:
            self.gates[kind].wait(10)
        if kind in self.fail:
            raise self.fail[kind]
        if key and key in self.fail:
            raise self.fail[key]
        if session not in self.users:
            raise WebError(401, "AUTH_REQUIRED")

    def validate(self, session, request_id, deadline):
        self.calls.append(("validate", session, None))
        self._check("validate", session)
        return self.users[session]

    def context(self, session, request_id, deadline, year=None):
        self.calls.append(("context", session, {"year": year}))
        self._check("context", session)
        found = self.contexts[session]
        # A list: one context per call (e.g. the revision changes between two reads).
        return (
            found.pop(0)
            if isinstance(found, list) and len(found) > 1
            else (found[0] if isinstance(found, list) else found)
        )

    def query(self, session, request_id, deadline, body):
        self.calls.append(("query", session, body))
        action = body["action"]
        part = body.get("page", body.get("movie_id"))
        self._check(action, session, f"{action}:{part}" if part is not None else None)
        if action in ("search", "discover", "person"):
            pages = self.lists[action]
            pages = pages if isinstance(pages, dict) else {1: pages}
            page = body.get("page", 1)
            found = {"action": action, "items": copy.deepcopy(pages.get(page, [])),
                     "page": page, "has_next": page < max(pages)}  # fmt: skip
            return found | {"person": self.person} if action == "person" else found
        if action == "upcoming":
            return self.upcoming
        movie_id = body["movie_id"]
        if action == "detail":
            if movie_id not in self.details:
                raise WebError(404, "NOT_FOUND")
            return self.details[movie_id]
        return self.offers.get(
            movie_id, {"movie_id": movie_id, "providers": [], "providers_status": "empty"}
        )

    def queries(self, action=None) -> list[dict]:
        return [
            b for k, _, b in self.calls if k == "query" and (not action or b["action"] == action)
        ]


def context(provider_codes, genre_ids=(878,), watched=()) -> dict:
    return {
        "revision": "rev-1",
        "preferences": {"genre_ids": list(genre_ids), "provider_codes": list(provider_codes)},
        "watched_movie_ids": list(watched),
        "high_rated_movie_ids": [],
        "report": {},
    }


def uses(*calls) -> dict:
    """A tool_use turn; each call is (name, input) or (name, input, toolUseId)."""
    blocks = [
        {"toolUse": {"toolUseId": c[2] if len(c) > 2 else f"tool-{next(_ids)}", "name": c[0],
                     "input": c[1]}}
        for c in calls
    ]  # fmt: skip
    return {
        "output": {"message": {"role": "assistant", "content": blocks}},
        "stopReason": "tool_use",
        "usage": {"inputTokens": 900, "outputTokens": 30},
    }


def final(answer) -> dict:
    text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
    return {
        "output": {"message": {"role": "assistant", "content": [{"text": text}]}},
        "stopReason": "end_turn",
        "usage": {"inputTokens": 1200, "outputTokens": 60},
    }


class FakeModel:
    """Bedrock converse replaced by a script of responses, exceptions or callables."""

    def __init__(self) -> None:
        self.script: list = []
        self.calls: list[tuple] = []
        self.options: list[dict] = []  # per call: temperature, max_tokens

    def __call__(self, messages, system, tool_config=None, **options):
        self.calls.append(copy.deepcopy((messages, system, tool_config)))
        self.options.append(options)
        step = self.script.pop(0) if self.script else final({"intent": "greeting"})
        if callable(step) and not isinstance(step, dict):
            step = step(messages)
        if isinstance(step, Exception):
            raise step
        return step


@pytest.fixture
def events():
    """threading.Event factory for gates that block fake model/Web calls. Every gate is opened
    at teardown, before the limiter fixture waits for the workers, so a failing test still
    lets its worker thread end (no thread or slot leaks into the next test)."""
    made: list[threading.Event] = []

    def new() -> threading.Event:
        made.append(threading.Event())
        return made[-1]

    yield new
    for event in made:
        event.set()


@pytest.fixture(autouse=True)
def bedrock_provider(monkeypatch):
    """Every test starts on Bedrock with no OpenAI key, whatever a local .env says: no test
    can reach the real OpenAI API (tests that need the OpenAI path fake its client)."""
    from app.clients import openai_api
    from app.core.config import settings

    monkeypatch.setattr(settings, "ai_provider", "bedrock")
    monkeypatch.setattr(settings, "openai_api_key", SecretStr(""))
    monkeypatch.setattr(openai_api, "_client", None)


@pytest.fixture(autouse=True)
def limiter(monkeypatch):
    fresh = ChatLimiter(10, 1, 4)
    monkeypatch.setattr(chat_api, "limiter", fresh)
    yield fresh
    # Every worker this test started must end (and return its slot) before the next test:
    # nothing may run on into another test's fakes, settings or limiter.
    wait_for(lambda: fresh.sizes()[1:] == (0, 0), 10)


@pytest.fixture
def web(monkeypatch):
    fake = FakeWeb()
    monkeypatch.setattr(web_module, "web", fake)
    return fake


@pytest.fixture
def model(monkeypatch):
    fake = FakeModel()
    monkeypatch.setattr(bedrock, "converse", fake)
    return fake


@pytest.fixture
def client(web, model):
    c = TestClient(app, headers={"Origin": ORIGIN})
    c.cookies.set("foglio_session", SESSION)
    return c


def body(*texts: str, **extra) -> dict:
    """Alternating user/assistant messages ending with the last (user) text."""
    roles = ["user", "assistant"] * len(texts)
    messages = [{"role": r, "content": t} for r, t in zip(roles, texts, strict=False)]
    return {"messages": messages, "locale": "ko-KR", **extra}


def parse(raw: str) -> list[tuple[str, dict]]:
    out = []
    for block in raw.split("\n\n"):
        lines = [line for line in block.split("\n") if line and not line.startswith(":")]
        if not lines:
            continue
        name = next(line[7:] for line in lines if line.startswith("event: "))
        data = [line[6:] for line in lines if line.startswith("data: ")]
        assert len(data) == 1, block  # one JSON line per event
        out.append((name, json.loads(data[0])))
    return out


def ask(client: TestClient, *texts: str, **extra):
    res = client.post("/api/ai/chat", json=body(*texts, **extra))
    return res, (parse(res.text) if res.status_code == 200 else None)


def text_of(events) -> str:
    return "".join(d["text"] for name, d in events if name == "delta")


def cards(events) -> list[dict]:
    found = [d["items"] for name, d in events if name == "movies"]
    assert len(found) <= 1  # movies at most once
    return found[0] if found else []


def wait_for(condition, seconds: float = 5.0) -> None:
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)
