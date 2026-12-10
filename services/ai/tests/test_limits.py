"""L-01..L-08 (L-06, L-07, L-09: tests/test_sse.py disconnect test)."""

import threading

from app.core.limits import ChatLimiter
from tests.conftest import SESSION, ask, final, wait_for


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def test_one_chat_per_user_at_a_time(client, model, web):  # L-01
    entered, gate = threading.Event(), threading.Event()

    def blocking(_):
        entered.set()
        gate.wait(5)
        return final({"intent": "greeting"})

    model.script = [blocking]
    first = threading.Thread(target=ask, args=(client, "첫 질문"))
    first.start()
    assert entered.wait(5)
    res, _ = ask(client, "두 번째")
    assert res.status_code == 429 and res.json()["error"]["code"] == "RATE_LIMITED"
    assert int(res.headers["Retry-After"]) >= 1
    web.users["sess-b"] = {"user_id": "user-b", "onboarding_completed": True}
    web.contexts["sess-b"] = web.contexts[SESSION]
    client.cookies.set("foglio_session", "sess-b")
    other, _ = ask(client, "다른 사용자")
    assert other.status_code == 200  # another user is not blocked
    gate.set()
    first.join(5)


def test_four_chats_in_the_service():  # L-02
    limiter = ChatLimiter(10, 1, 4)
    assert [limiter.acquire(f"u{i}") for i in range(4)] == [None] * 4
    assert limiter.acquire("u4") == 5
    limiter.release("u0")
    assert limiter.acquire("u4") is None


def test_ten_requests_per_minute():  # L-03, L-08
    clock = Clock()
    limiter = ChatLimiter(10, 1, 4, now=clock)
    for _ in range(10):
        assert limiter.acquire("a") is None
        limiter.release("a")
        clock.t += 1
    assert limiter.acquire("a") == 50  # the first of the ten leaves the window in 50 s
    clock.t += 50
    assert limiter.acquire("a") is None
    limiter.release("a")
    assert limiter.acquire("b") is None
    limiter.release("b")
    clock.t += 61
    limiter.acquire("c")
    assert limiter.sizes() == (1, 1, 1)  # a and b expired and were dropped


def test_rate_limit_over_http(client, model, limiter):  # L-03
    limiter.per_minute = 1
    assert ask(client, "하나")[0].status_code == 200
    res, _ = ask(client, "둘")
    assert res.status_code == 429 and 1 <= int(res.headers["Retry-After"]) <= 60
    assert res.headers["Cache-Control"] == "no-store" and len(model.calls) == 1


def test_slot_is_returned_after_success(client, model, limiter):  # L-04
    for _ in range(3):
        assert ask(client, "안녕")[0].status_code == 200
        wait_for(lambda: limiter.sizes()[1:] == (0, 0))


def test_slot_is_returned_after_a_failure(client, model, limiter):  # L-05
    model.script = [ValueError("x")]
    ask(client, "안녕")
    wait_for(lambda: limiter.sizes()[1:] == (0, 0))


def test_a_late_worker_releases_only_its_own_limiter(client, model, monkeypatch):  # CI #72
    """A worker that outlives its request (deadline) must return its slot to the limiter it
    was taken from, even if chat_api.limiter has been replaced meanwhile (as the per-test
    fixture does), and only once."""
    from app.api import chat as chat_api
    from app.core.config import settings
    from app.services import orchestrator

    monkeypatch.setattr(settings, "kino_deadline_seconds", 0.3)
    monkeypatch.setattr(orchestrator, "MIN_CALL_SECONDS", 0.0)
    entered, gate = threading.Event(), threading.Event()

    def blocking(_):
        entered.set()
        gate.wait(5)
        return final({"intent": "greeting"})

    model.script = [blocking]
    first = chat_api.limiter
    res, _ = ask(client, "안녕")  # ends at the deadline; the worker is still blocked
    assert res.status_code == 200 and entered.is_set() and first.sizes()[1:] == (1, 1)
    second = ChatLimiter(10, 1, 4)
    monkeypatch.setattr(chat_api, "limiter", second)
    assert second.acquire("someone-else") is None
    gate.set()
    wait_for(lambda: first.sizes()[1:] == (0, 0))
    assert second.sizes()[1:] == (1, 1)  # untouched by the other request's release


def test_release_without_a_slot_changes_nothing():
    limiter = ChatLimiter(10, 1, 4)
    assert limiter.acquire("a") is None
    limiter.release("b")  # never acquired
    assert limiter.sizes()[1:] == (1, 1)
    limiter.release("a")
    limiter.release("a")  # second release of the same slot
    assert limiter.sizes()[1:] == (0, 0)
    assert limiter.acquire("c") is None and limiter.sizes()[1:] == (1, 1)
