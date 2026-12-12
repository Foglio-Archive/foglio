"""FGL-09-B-R3: the OpenAI (GPT-6 Luna) provider. The official SDK runs against a fake HTTP
transport (httpx.MockTransport): real request/response serialisation and SDK error classes, no
network and no key. Real-API runs are separate (docs/evidence/FGL-09-B-R3.md)."""

import json
import logging

import httpx2 as httpx  # the HTTP library openai 3.x uses
import openai as sdk
import pytest
from pydantic import SecretStr, ValidationError

from app.clients import bedrock, llm, openai_api
from app.core.config import Settings, settings
from app.core.errors import ModelError
from tests.conftest import NETFLIX, ask, candidate, cards, final, text_of
from tests.test_quiz_generate import FACTS, expected, game_token, valid  # noqa: F401
from tests.test_quiz_generate import post as quiz_post
from tests.test_taste import REV, ctx
from tests.test_taste import answer as taste_answer
from tests.test_taste import post as taste_post

ANSWER = {"intent": "recommend", "selected_movies": [{"movie_id": 1}, {"movie_id": 2}]}


def usage(inp=1000, out=200, cached=0, reasoning=50) -> dict:
    return {"input_tokens": inp, "input_tokens_details": {"cached_tokens": cached},
            "output_tokens": out, "output_tokens_details": {"reasoning_tokens": reasoning},
            "total_tokens": inp + out}  # fmt: skip


def response(*output, status="completed", incomplete=None, **use) -> dict:
    return {"id": "resp_1", "object": "response", "created_at": 1, "status": status,
            "model": "gpt-6-luna", "output": list(output), "usage": usage(**use),
            "incomplete_details": {"reason": incomplete} if incomplete else None, "error": None,
            "parallel_tool_calls": True, "tool_choice": "auto", "tools": []}  # fmt: skip


def reasoning(n=1) -> dict:
    return {"type": "reasoning", "id": f"rs_{n}", "summary": [], "encrypted_content": f"ENC{n}"}


def call(name, args, call_id="call_1") -> dict:
    return {"type": "function_call", "id": f"fc_{call_id}", "call_id": call_id, "name": name,
            "arguments": args if isinstance(args, str) else json.dumps(args),
            "status": "completed"}  # fmt: skip


def message(value) -> dict:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return {"type": "message", "id": "msg_1", "role": "assistant", "status": "completed",
            "content": [{"type": "output_text", "text": text, "annotations": []}]}  # fmt: skip


def error(status, code=None, kind="invalid_request_error") -> tuple:
    return status, {"error": {"message": "redacted", "type": kind, "code": code}}


class FakeOpenAI:
    """Scripted Responses API: each step is a response body, (status, body) or an exception."""

    def __init__(self) -> None:
        self.script: list = []
        self.requests: list[dict] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(json.loads(request.content))
        step = self.script.pop(0) if self.script else response(message({"intent": "greeting"}))
        if isinstance(step, Exception):
            raise step
        status, body = step if isinstance(step, tuple) else (200, step)
        return httpx.Response(status, json=body)


@pytest.fixture
def oa(monkeypatch):
    fake = FakeOpenAI()
    monkeypatch.setattr(settings, "ai_provider", "openai")
    monkeypatch.setattr(settings, "openai_api_key", SecretStr("sk-test-not-real"))
    monkeypatch.setattr(openai_api, "_client", sdk.OpenAI(
        api_key="sk-test-not-real", max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(fake.handler))))  # fmt: skip
    return fake


@pytest.fixture
def on_netflix(web):
    for movie_id in range(1, 10):
        web.offers[movie_id] = {"movie_id": movie_id, "providers": [NETFLIX],
                                "providers_status": "available"}  # fmt: skip


def ids(events) -> list[int]:
    return [c["movie"]["id"] for c in cards(events)]


# --- T-01..T-08: provider and settings ------------------------------------------------------


def test_t01_t02_provider_choice(oa, model, client, web, on_netflix):
    web.lists["discover"] = [candidate(1), candidate(2)]
    oa.script = [response(call("discover_movies", {"genre_ids": [878]})), response(message(ANSWER))]
    _, events = ask(client, "SF 영화 추천해줘")
    assert ids(events) == [1, 2] and len(oa.requests) == 2 and model.calls == []
    settings.ai_provider = "bedrock"
    model.script = [final({"intent": "greeting"})]
    _, events = ask(client, "안녕")
    assert len(model.calls) == 1 and len(oa.requests) == 2  # Bedrock, OpenAI untouched


def test_t03_t04_t05_settings_validation():
    with pytest.raises(ValidationError):
        Settings(ai_provider="azure")
    with pytest.raises(ValidationError) as caught:
        Settings(ai_provider="openai", openai_api_key="")
    assert "OPENAI_API_KEY" in str(caught.value)
    with pytest.raises(ValidationError) as caught:  # another error next to a real-looking key
        Settings(openai_api_key="sk-secret-value-123", ai_provider="azure")
    assert "sk-secret-value-123" not in str(caught.value)
    assert Settings(ai_provider="bedrock", openai_api_key="").ai_provider == "bedrock"
    assert Settings(ai_provider="").ai_provider == "bedrock"  # AI_PROVIDER= (empty)
    assert Settings(ai_provider="openai", openai_api_key="sk-x").ai_provider == "openai"


def test_t06_t07_t08_feature_models_and_effort(oa):
    s = settings
    s.openai_model_id, s.openai_quiz_model_id = "gpt-6-luna", "gpt-6-luna-quiz"
    assert [openai_api.model_for(f) for f in ("chat", "taste", "quiz")] == [
        "gpt-6-luna", "gpt-6-luna", "gpt-6-luna-quiz"]  # fmt: skip
    s.openai_quiz_model_id = ""
    s.openai_chat_reasoning_effort = "medium"  # per-feature effort is honoured
    for feature, effort in (("chat", "medium"), ("taste", "low"), ("quiz", "low")):
        oa.script = [response(message({"intent": "greeting"}))]
        llm.converse([{"role": "user", "content": [{"text": "x"}]}], [{"text": "sys"}],
                     feature=feature, temperature=0.3, max_tokens=1024)  # fmt: skip
        sent = oa.requests[-1]
        assert sent["reasoning"] == {"effort": effort} and sent["model"] == "gpt-6-luna"
        assert sent["store"] is False and "temperature" not in sent and "top_p" not in sent
        assert sent["max_output_tokens"] >= 4096 and sent["instructions"] == "sys"
        assert sent["include"] == ["reasoning.encrypted_content"]
    assert llm.model_label("chat") == "openai:gpt-6-luna:medium"
    assert Settings().openai_chat_reasoning_effort == "low"  # the default


# --- T-09..T-13: function calling ----------------------------------------------------------


def test_t09_t11_t13_single_call_and_reasoning_round_trip(oa, client, web, on_netflix):
    web.lists["discover"] = [candidate(1), candidate(2)]
    oa.script = [response(reasoning(1), call("discover_movies", {"genre_ids": [878]}, "call_A")),
                 response(reasoning(2), message(ANSWER))]  # fmt: skip
    _, events = ask(client, "SF 영화 추천해줘")
    assert ids(events) == [1, 2]
    first, second = oa.requests
    assert [t["name"] for t in first["tools"]] == [
        "search_movies",
        "discover_movies",
        "get_movie_details",
        "get_watch_providers",
        "search_person_movies",
    ]
    assert all(t["type"] == "function" for t in first["tools"])  # no built-in tools
    kinds = [(i.get("type"), i.get("role")) for i in second["input"]]
    assert kinds == [(None, "user"), ("reasoning", None), ("function_call", None),
                     ("function_call_output", None)]  # fmt: skip
    assert second["input"][1]["encrypted_content"] == "ENC1"  # passed back unchanged
    assert second["input"][2]["call_id"] == second["input"][3]["call_id"] == "call_A"
    assert json.loads(second["input"][3]["output"])["movies"][0]["movie_id"] == 1
    assert "ENC" not in str(events)  # reasoning never reaches the user


def test_t10_parallel_calls_keep_their_ids(oa, client, web, on_netflix):
    web.lists["discover"] = [candidate(1)]
    web.lists["search"] = [candidate(2)]
    oa.script = [response(call("discover_movies", {}, "call_1"),
                          call("search_movies", {"q": "영화"}, "call_2")),
                 response(message(ANSWER))]  # fmt: skip
    ask(client, "영화 추천해줘")
    outputs = [i for i in oa.requests[1]["input"] if i.get("type") == "function_call_output"]
    assert [o["call_id"] for o in outputs] == ["call_1", "call_2"]
    assert "movies" in outputs[0]["output"] and "movies" in outputs[1]["output"]


def test_t12_unknown_tools_and_bad_arguments_never_run(oa, client, web):
    oa.script = [response(call("delete_records", {"all": True}, "c1"),
                          call("discover_movies", "{not json", "c2"),
                          call("discover_movies", {"genre_ids": [878], "url": "http://x"}, "c3")),
                 response(message({"intent": "greeting"}))]  # fmt: skip
    ask(client, "추천해줘")
    assert web.queries() == []  # nothing reached Web
    outputs = {o["call_id"]: o["output"] for o in oa.requests[1]["input"]
               if o.get("type") == "function_call_output"}  # fmt: skip
    assert "허용되지 않은 도구" in outputs["c1"]
    assert "올바르지 않다" in outputs["c2"] and "올바르지 않다" in outputs["c3"]


# --- T-14..T-19: output checks, budgets, deadline ------------------------------------------


def test_t14_bad_json_gets_one_repair(oa, client):
    oa.script = [response(message("추천은 이렇게 할게")), response(message({"intent": "greeting"}))]
    _, events = ask(client, "안녕")
    assert len(oa.requests) == 2 and text_of(events).startswith("안녕, 영화 도우미 키노야")


def test_t15_incomplete_is_never_an_answer(oa, client):
    oa.script = [response(reasoning(), message('{"intent": "recom'), status="incomplete",
                          incomplete="max_output_tokens")]  # fmt: skip
    _, events = ask(client, "추천해줘")
    assert events[-1][0] == "error" and events[-1][1]["code"] == "AI_UNAVAILABLE"
    with pytest.raises(ModelError, match="OpenAIIncomplete:max_output_tokens"):
        oa.script = [response(message("{}"), status="incomplete", incomplete="max_output_tokens")]
        llm.converse([{"role": "user", "content": [{"text": "x"}]}], [])


def test_t16_usage_is_counted(oa, client, web, caplog, on_netflix):
    caplog.set_level(logging.INFO, logger="app.kino")
    web.lists["discover"] = [candidate(1), candidate(2)]
    oa.script = [
        response(call("discover_movies", {}), inp=2000, cached=1500, out=100, reasoning=40),
        response(message(ANSWER), inp=2500, cached=2000, out=150, reasoning=60),
    ]
    ask(client, "추천해줘")
    line = next(r.getMessage() for r in caplog.records if r.name == "app.kino")
    for part in (
        "model=openai:gpt-6-luna:medium",
        "input_tokens=4500 ",
        "output_tokens=250 ",
        "cached_tokens=3500 ",
        "reasoning_tokens=100 ",
    ):
        assert part in line, part
    assert "sk-test" not in line


def test_t17_t18_call_budgets(oa, client, web):
    web.lists["discover"] = {p: [candidate(p * 10)] for p in range(1, 7)}
    oa.script = [response(call("discover_movies", {"page": p}, f"c{p}")) for p in range(1, 8)]
    ask(client, "추천해줘")
    assert len(oa.requests) == 6 and len(web.queries("discover")) == 5


def test_t19_each_call_gets_at_most_the_time_left(monkeypatch):
    seen = {}

    class Stub:
        class responses:  # noqa: N801
            @staticmethod
            def create(**kw):
                seen.update(kw)
                return sdk.types.responses.Response.construct(**response(message("{}")))

    import time

    monkeypatch.setattr(settings, "ai_provider", "openai")
    monkeypatch.setattr(openai_api, "_client", Stub())
    llm.converse([{"role": "user", "content": [{"text": "x"}]}], [], deadline=time.monotonic() + 7)
    assert seen["timeout"].read <= 7 and seen["timeout"].connect == 3
    llm.converse(
        [{"role": "user", "content": [{"text": "x"}]}], [], deadline=time.monotonic() + 600
    )
    assert seen["timeout"].read == openai_api.READ_SECONDS  # never longer than a single call


def test_t19_timeouts_end_as_retryable_errors(oa, client):
    oa.script = [httpx.ReadTimeout("slow")]
    _, events = ask(client, "추천해줘")
    assert events[-1][1] == {"code": "AI_UNAVAILABLE", "message": "잠시 후 다시 시도해 줘.",
                             "retryable": True}  # fmt: skip
    assert len(oa.requests) == 1  # no SDK retry


# --- T-20..T-23: provider errors -------------------------------------------------------------


@pytest.mark.parametrize(
    ("step", "code"),
    [(error(401, "invalid_api_key", "invalid_request_error"), "OpenAIAuthentication"),
     (error(403, None, "permission_error"), "OpenAIPermissionDenied"),
     (error(404, "model_not_found"), "OpenAIModelNotFound"),
     (error(429, "rate_limit_exceeded", "requests"), "OpenAIRateLimited"),
     (error(429, "insufficient_quota", "insufficient_quota"), "OpenAIQuotaExceeded"),
     (error(400, "invalid_value"), "OpenAIBadRequest"),
     (error(500, None, "server_error"), "OpenAIServerError"),
     (error(503, None, "server_error"), "OpenAIServerError")],
)  # fmt: skip
def test_t20_t23_provider_errors(oa, client, caplog, step, code):
    caplog.set_level(logging.WARNING, logger="app.kino")
    oa.script = [step]
    with pytest.raises(ModelError) as caught:
        llm.converse([{"role": "user", "content": [{"text": "x"}]}], [])
    assert str(caught.value) == code and len(oa.requests) == 1  # one attempt, code only
    oa.script = [step]
    _, events = ask(client, "추천해줘")
    # A provider problem is never the user's login problem (AUTH_REQUIRED) or a Web outage.
    assert events[-1][1]["code"] == "AI_UNAVAILABLE" and events[-1][1]["retryable"] is True
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert f"code={code}" in logged and "redacted" not in logged and "sk-test" not in logged


# --- T-26, T-27: taste and quiz on OpenAI ------------------------------------------------------


def test_t26_taste_on_openai(oa, client, web):
    web.contexts[next(iter(web.users))] = ctx()
    web.lists["discover"] = [candidate(i, genres=(878,)) for i in (1, 2, 3, 4)]
    body = json.loads(taste_answer()["output"]["message"]["content"][0]["text"])
    oa.script = [response(message(body))]
    res = taste_post(client)
    assert res.status_code == 200 and res.json()["report_revision"] == REV
    assert [r["id"] for r in res.json()["recommendations"]] == [1, 2, 3]
    sent = oa.requests[0]
    assert sent["reasoning"] == {"effort": "low"} and "tools" not in sent
    assert "temperature" not in sent
    res = taste_post(client, {"year": None, "report_revision": "rev-old"})
    assert res.status_code == 409 and len(oa.requests) == 1  # stale revision: no model call


def test_t27_quiz_on_openai(oa, client):
    from fastapi.testclient import TestClient

    from app.main import app

    game = TestClient(app)
    body = {"questions": valid()}
    oa.script = [response(message(body))]
    res = quiz_post(game)
    assert res.status_code == 200
    assert res.json() == {"questions": [expected(f) for f in FACTS[:5]]}
    sent = oa.requests[0]
    assert sent["reasoning"] == {"effort": "low"} and "temperature" not in sent
    # the model may not move the answer: a different correct id than the verified fact is refused
    bad = {"questions": [dict(q, correct_candidate_id="cand-02") for q in valid()]}
    oa.script = [response(message(bad))]
    assert quiz_post(game).status_code == 502  # the server's own answer check still decides


# --- T-30: rollback --------------------------------------------------------------------------


def test_t30_rollback_is_the_provider_setting(oa, model, client, web, on_netflix):
    settings.ai_provider = "bedrock"
    model.script = [final({"intent": "greeting"})]
    ask(client, "안녕")
    assert len(model.calls) == 1 and oa.requests == []
    assert llm.model_label("chat") == f"bedrock:{bedrock.model_for('chat')}"
    settings.ai_provider = "openai"
    oa.script = [response(message({"intent": "greeting"}))]
    ask(client, "안녕")
    assert len(oa.requests) == 1 and len(model.calls) == 1
