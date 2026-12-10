"""S-01..S-13: event order, pre-stream JSON errors, heartbeat, cancel, failures, recovery."""

import asyncio
import re
import threading
import time

import pytest

from app.api import chat as chat_api
from app.clients.bedrock import BedrockError
from app.clients.web import WebError
from app.core.config import settings
from app.services import orchestrator
from app.services.orchestrator import TEXT, Cancelled, Chat
from tests.conftest import (
    NETFLIX,
    SESSION,
    ask,
    candidate,
    cards,
    facts,
    final,
    parse,
    text_of,
    uses,
    wait_for,
)


def names(events) -> list[str]:
    return [n for n, _ in events]


def test_start_delta_movies_done(client, model, web):  # S-01
    web.lists["discover"] = [candidate(1)]
    web.offers[1] = {"movie_id": 1, "providers": [NETFLIX], "providers_status": "available"}
    model.script = [
        uses(("discover_movies", {})),
        final({"intent": "recommend", "selected_movies": [{"movie_id": 1}]}),
    ]
    res, events = ask(client, "추천해줘")
    order = names(events)
    assert order[0] == "start" and order[-2:] == ["movies", "done"]
    assert set(order[1:-2]) == {"delta"}
    assert events[0][1]["request_id"] == res.headers["X-Request-ID"]
    assert events[-1][1] == {"finish_reason": "stop"}


def test_answer_without_cards(client, model):  # S-02
    model.script = [final({"intent": "greeting"})]
    _, events = ask(client, "안녕")
    assert "movies" not in names(events) and names(events)[-1] == "done"
    assert text_of(events) == TEXT["greeting"]


def test_error_is_never_followed_by_done(client, model):  # S-03, S-12
    model.script = [BedrockError("ThrottlingException")]
    _, events = ask(client, "안녕")
    assert names(events) == ["start", "error"]
    assert events[-1][1] == {
        "code": "AI_UNAVAILABLE",
        "message": "잠시 후 다시 시도해 줘.",
        "retryable": True,
    }


@pytest.mark.parametrize(
    "setup,status,code",
    [
        ("no-cookie", 401, "AUTH_REQUIRED"),
        ("bad-cookie", 401, "AUTH_REQUIRED"),
        ("expired", 401, "AUTH_REQUIRED"),
        ("onboarding", 409, "ONBOARDING_REQUIRED"),
        ("web-down", 503, "UPSTREAM_UNAVAILABLE"),
        ("no-origin", 403, "CSRF_REJECTED"),
        ("evil-origin", 403, "CSRF_REJECTED"),
        ("text", 415, "UNSUPPORTED_MEDIA_TYPE"),
    ],
)
def test_failures_before_the_stream_are_json(client, model, web, setup, status, code):  # S-04
    headers, data = {}, None
    if setup == "no-cookie":
        client.cookies.clear()
    elif setup == "bad-cookie":
        client.cookies.clear()
        headers = {"Cookie": "foglio_session=ab@cd%0d%0aX-Evil:1"}
    elif setup == "expired":
        web.users.clear()
    elif setup == "onboarding":
        web.users[SESSION]["onboarding_completed"] = False
    elif setup == "web-down":
        web.fail["validate"] = WebError(503, "UPSTREAM_UNAVAILABLE")
    elif setup == "no-origin":
        client.headers.pop("Origin")
    elif setup == "evil-origin":
        headers = {"Origin": "https://evil.example"}
    else:
        headers, data = {"Content-Type": "text/plain"}, '{"messages":[]}'
    if data is None:
        res = client.post("/api/ai/chat", json={"messages": [], "locale": "x"}, headers=headers)
    else:
        res = client.post("/api/ai/chat", content=data, headers=headers)
    assert res.status_code == status
    assert res.headers["content-type"] == "application/json"
    assert res.headers["Cache-Control"] == "no-store"
    error = res.json()["error"]
    assert error["code"] == code and error["request_id"] == res.headers["X-Request-ID"]
    assert model.calls == []
    if setup == "bad-cookie":
        assert web.calls == []  # a malformed cookie is never forwarded


def test_utf8_and_event_format(client, model, web):  # S-05
    web.lists["search"] = [candidate(1, title="인터스텔라")]
    web.details[1] = facts(1, title="인터스텔라")
    model.script = [
        uses(("search_movies", {"q": "인터스텔라"})),
        final({"intent": "movie_info", "movie_id": 1}),
    ]
    res = client.post(
        "/api/ai/chat",
        json={"messages": [{"role": "user", "content": "인터스텔라 🚀"}], "locale": "ko-KR"},
    )
    assert res.headers["content-type"].startswith("text/event-stream")
    assert res.headers["Cache-Control"] == "no-store"
    raw = res.content.decode("utf-8")
    assert re.fullmatch(r"(event: [a-z]+\ndata: [^\n]+\n\n)+", raw)
    events = parse(raw)
    assert "\n" in text_of(events) and "「인터스텔라」" in text_of(events)  # multi-line text


def test_heartbeat_while_the_model_is_slow(client, model, monkeypatch):  # S-06, S-07
    monkeypatch.setattr(settings, "kino_heartbeat_seconds", 0.05)

    def slow(_):
        time.sleep(0.4)
        return final({"intent": "greeting"})

    model.script = [slow]
    res = client.post(
        "/api/ai/chat", json={"messages": [{"role": "user", "content": "안녕"}], "locale": "ko-KR"}
    )
    assert res.text.count(": ping\n\n") >= 3
    assert res.text.index(": ping") > res.text.index("event: start")
    assert text_of(parse(res.text)) == TEXT["greeting"] and res.text.endswith(
        'event: done\ndata: {"finish_reason":"stop"}\n\n'
    )


def start_job(web, limiter, user="user-a"):
    """The route's own steps (slot, worker, release on completion) without HTTP."""
    assert limiter.acquire(user) is None
    job = Chat(web, SESSION, "req-test", time.monotonic() + 90, threading.Event())
    future = chat_api.executor.submit(orchestrator.run, job, [{"role": "user", "content": "x"}])
    future.add_done_callback(lambda _: limiter.release(user))
    return job, future


def test_disconnect_cancels_and_keeps_the_slot_until_the_call_ends(
    web, model, limiter, monkeypatch
):  # S-08, S-09, L-06, L-07, L-09
    monkeypatch.setattr(settings, "kino_heartbeat_seconds", 0.02)
    entered, gate = threading.Event(), threading.Event()

    def blocking(_):
        entered.set()
        gate.wait(5)
        return uses(("search_movies", {"q": "x"}))

    model.script = [blocking, final({"intent": "greeting"})]
    job, future = start_job(web, limiter)

    async def client_goes_away():
        stream = chat_api.stream("req-test", future, job.cancel)
        assert (await anext(stream)).startswith("event: start")
        await asyncio.to_thread(entered.wait, 5)
        beats = [await anext(stream) for _ in range(3)]  # the loop runs while Bedrock blocks
        await stream.aclose()
        return beats

    assert asyncio.run(client_goes_away()) == [": ping\n\n"] * 3
    assert job.cancel.is_set()
    assert limiter.sizes()[1:] == (1, 1)  # the Bedrock call is still running: slot kept
    gate.set()
    wait_for(future.done)
    wait_for(lambda: limiter.sizes()[1:] == (0, 0))
    assert isinstance(future.exception(), Cancelled)
    assert len(model.calls) == 1 and web.queries() == []  # nothing after the cancel


def test_web_failures(client, model, web):  # S-11
    web.fail["search"] = WebError(503, "UPSTREAM_UNAVAILABLE")
    model.script = [uses(("search_movies", {"q": "x"}, "t1")), final({"intent": "greeting"})]
    _, events = ask(client, "찾아줘")
    result = model.calls[1][0][-1]["content"][0]["toolResult"]
    assert result["status"] == "error" and names(events)[-1] == "done"  # the model is told
    web.fail["context"] = WebError(503, "UPSTREAM_UNAVAILABLE")
    _, events = ask(client, "찾아줘")
    assert names(events) == ["start", "error"]
    assert events[-1][1]["code"] == "UPSTREAM_UNAVAILABLE" and events[-1][1]["retryable"]
    web.fail["context"] = WebError(401, "AUTH_REQUIRED")  # session ended mid-chat
    _, events = ask(client, "찾아줘")
    assert events[-1][1] == {
        "code": "AUTH_REQUIRED",
        "message": "로그인이 필요해.",
        "retryable": False,
    }


def test_bedrock_failure_mid_loop(client, model, web):  # S-12
    model.script = [uses(("search_movies", {"q": "x"})), BedrockError("ReadTimeoutError")]
    _, events = ask(client, "찾아줘")
    assert names(events) == ["start", "error"] and events[-1][1]["code"] == "AI_UNAVAILABLE"


def test_retry_after_an_error_recovers(client, model, limiter):  # S-13, L-05
    model.script = [RuntimeError("boom"), final({"intent": "greeting"})]
    _, events = ask(client, "안녕")
    assert names(events) == ["start", "error"] and "boom" not in str(events)
    assert limiter.sizes()[1:] == (0, 0)
    res, events = ask(client, "안녕")
    assert res.status_code == 200 and text_of(events) == TEXT["greeting"]


def test_raw_model_text_never_reaches_the_user(client, model, web):  # S-10
    model.script = [final('RAW-TOKEN 먼저 말할게 {"intent": "greeting", "say": "RAW-SAY"} RAW-END')]
    res, events = ask(client, "안녕")
    assert "RAW" not in res.text and text_of(events) == TEXT["greeting"]
    assert cards(events) == []
