"""R1-02: one absolute deadline for the SSE response, the worker and every external call.

Short test deadlines stand in for the real 90 s. Slow model/Web calls block on an Event the
test opens after its checks, so no assertion depends on a fixed sleep."""

import threading
import time

from app.clients import bedrock
from app.core.config import settings
from app.services import orchestrator
from app.services.orchestrator import TEXT, TIMEOUT
from tests.conftest import SESSION, ask, candidate, context, final, text_of, uses, wait_for

TIMEOUT_EVENT = ("error", {"code": "AI_UNAVAILABLE", "message": TIMEOUT[1], "retryable": True})


def short_deadline(monkeypatch, seconds=0.3, heartbeat=5.0):
    monkeypatch.setattr(settings, "kino_deadline_seconds", seconds)
    monkeypatch.setattr(settings, "kino_heartbeat_seconds", heartbeat)
    monkeypatch.setattr(orchestrator, "MIN_CALL_SECONDS", 0.0)


def blocking(gate, then, entered=None):
    """A model step that blocks like a slow Bedrock call until the test opens `gate`."""

    def step(_):
        if entered:
            entered.set()
        gate.wait(10)
        return then

    return step


def timed_ask(client, text="찾아줘"):
    started = time.monotonic()
    res, events = ask(client, text)
    return res, events, time.monotonic() - started


def test_normal_answer_keeps_the_event_order(client, model, monkeypatch):
    short_deadline(monkeypatch, seconds=5)
    model.script = [final({"intent": "greeting"})]
    _, events, _ = timed_ask(client, "안녕")
    assert [n for n, _ in events][0] == "start" and events[-1][0] == "done"
    assert text_of(events) == TEXT["greeting"]


def test_model_call_past_the_deadline(client, model, web, limiter, monkeypatch):
    short_deadline(monkeypatch)
    gate = threading.Event()
    model.script = [blocking(gate, uses(("search_movies", {"q": "x"})))]
    res, events, elapsed = timed_ask(client)
    # The response came back while the worker is still blocked inside the "Bedrock" call.
    assert res.status_code == 200 and events[0][0] == "start"
    assert events[-1] == TIMEOUT_EVENT and "done" not in [n for n, _ in events]
    assert elapsed < 3
    assert limiter.sizes()[1:] == (1, 1)  # the worker is still inside the call: slot kept
    gate.set()
    wait_for(lambda: limiter.sizes()[1:] == (0, 0))  # returned once the call really ends
    assert len(model.calls) == 1 and web.queries() == []  # no tool or model call afterwards


def test_web_call_past_the_deadline(client, model, web, limiter, monkeypatch):
    short_deadline(monkeypatch)
    web.gates["discover"] = gate = threading.Event()
    model.script = [uses(("discover_movies", {})), final({"intent": "greeting"})]
    _, events, elapsed = timed_ask(client)
    assert events[-1] == TIMEOUT_EVENT and elapsed < 3
    assert limiter.sizes()[1:] == (1, 1)
    gate.set()
    wait_for(lambda: limiter.sizes()[1:] == (0, 0))
    assert len(model.calls) == 1  # the model is not called again after the deadline


def test_context_lookup_past_the_deadline(client, model, web, limiter, monkeypatch):
    short_deadline(monkeypatch)
    web.gates["context"] = gate = threading.Event()
    _, events, elapsed = timed_ask(client)
    assert events[-1] == TIMEOUT_EVENT and elapsed < 3
    gate.set()
    wait_for(lambda: limiter.sizes()[1:] == (0, 0))
    assert model.calls == []


def test_heartbeat_wait_never_passes_the_deadline(client, model, limiter, monkeypatch):
    short_deadline(monkeypatch, seconds=0.3, heartbeat=10.0)  # one heartbeat > the whole budget
    gate = threading.Event()
    model.script = [blocking(gate, final({"intent": "greeting"}))]
    res, events, elapsed = timed_ask(client)
    assert events[-1] == TIMEOUT_EVENT and elapsed < 3
    assert ": ping" not in res.text
    gate.set()
    wait_for(lambda: limiter.sizes()[1:] == (0, 0))


def test_late_result_is_discarded(client, model, limiter, monkeypatch):
    short_deadline(monkeypatch)
    gate = threading.Event()
    model.script = [blocking(gate, final({"intent": "greeting"}))]
    res, events, _ = timed_ask(client, "안녕")
    gate.set()  # the result is produced only after the stream already ended
    assert events[-1] == TIMEOUT_EVENT
    assert "delta" not in res.text and TEXT["greeting"] not in res.text
    wait_for(lambda: limiter.sizes()[1:] == (0, 0))


def test_other_users_are_not_affected(client, model, web, limiter, monkeypatch):
    short_deadline(monkeypatch, seconds=0.3)
    entered, gate = threading.Event(), threading.Event()
    model.script = [blocking(gate, final({"intent": "greeting"}), entered)]
    _, events, _ = timed_ask(client)
    assert events[-1] == TIMEOUT_EVENT and entered.is_set()
    monkeypatch.setattr(settings, "kino_deadline_seconds", 5.0)
    web.users["sess-b"] = {"user_id": "user-b", "onboarding_completed": True}
    web.contexts["sess-b"] = context(["netflix"])
    client.cookies.set("foglio_session", "sess-b")
    res, events, _ = timed_ask(client, "안녕")  # A's worker still holds its own slot
    assert res.status_code == 200 and events[-1][0] == "done"
    assert limiter.sizes()[1] == 1  # only A's (still blocked) slot
    client.cookies.set("foglio_session", SESSION)
    gate.set()
    wait_for(lambda: limiter.sizes()[1:] == (0, 0))


def test_no_call_starts_without_enough_time(client, model, web, monkeypatch):
    monkeypatch.setattr(settings, "kino_deadline_seconds", 2.0)  # < MIN_CALL_SECONDS (3 s)
    web.lists["discover"] = [candidate(1)]
    _, events, _ = timed_ask(client)
    assert events[-1] == TIMEOUT_EVENT and model.calls == []


def test_bedrock_client_never_retries_past_the_budget(monkeypatch):
    monkeypatch.setattr(bedrock, "_client", None)
    client = bedrock.client()
    config = client.meta.config
    assert config.retries["total_max_attempts"] == 1  # one attempt: no hidden SDK retries
    assert config.connect_timeout + config.read_timeout < settings.kino_deadline_seconds
    monkeypatch.setattr(bedrock, "_client", None)
