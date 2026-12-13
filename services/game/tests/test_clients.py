import asyncio
import json
from uuid import uuid4

import httpx2
import pytest

from app.clients import AiGenerateClient, InternalHttp, WebAuthClient, WebFactsClient, clients
from app.core.config import Settings
from app.core.errors import ApiError
from app.schemas import CreateSession
from tests.test_quiz import FakeFacts


@pytest.fixture
def transport(monkeypatch):
    # 실제 HTTP 연결 대신 요청과 타임아웃 설정을 기록하는 전송 계층을 쓴다.
    requests, options = [], []
    state = {"status": 200, "body": {}, "error": None, "raw": None}
    original = httpx2.AsyncClient

    def handler(request):
        # 서비스 요청 원문은 테스트 메모리에서만 확인한다.
        requests.append(request)
        if state["error"]:
            raise state["error"]("upstream private detail", request=request)
        if state["raw"] is not None:
            return httpx2.Response(state["status"], content=state["raw"])
        return httpx2.Response(state["status"], json=state["body"])

    def client(**kwargs):
        # 네트워크 접근과 환경 프록시 사용이 발생하지 않게 강제한다.
        options.append(kwargs)
        return original(**kwargs, transport=httpx2.MockTransport(handler))

    monkeypatch.setattr(httpx2, "AsyncClient", client)
    return state, requests, options


def web():
    # 테스트용 인증값과 내부 DNS만 사용한다.
    return InternalHttp("http://web:8000", "X-Test-Service", "web-secret")


def test_cookie_only_auth_and_facts_no_cookie(transport):
    # 인증 쿠키가 다음 사실 조회로 전파되지 않고 제한된 조건만 전송된다.
    state, requests, options = transport
    state["body"] = {"user_id": str(uuid4()), "onboarding_completed": True}
    auth = WebAuthClient(web())
    assert asyncio.run(auth.validate("user-session")).onboarding_completed
    assert requests[0].headers["cookie"] == "foglio_session=user-session"
    assert requests[0].headers["X-Test-Service"] == "web-secret"
    assert requests[0].content == b""
    state["body"] = FakeFacts().data.model_dump()
    asyncio.run(WebFactsClient(auth.http).fetch(CreateSession(mode="genre", genre_id=28)))
    assert requests[1].url.path == "/internal/quiz/facts"
    assert dict(requests[1].url.params) == {"mode": "genre", "genre_id": "28", "count": "5"}
    assert "cookie" not in requests[1].headers
    assert requests[1].extensions["timeout"]["read"] == 5.0
    assert all(not o["follow_redirects"] and not o["trust_env"] for o in options)


def test_generate_only_facts_and_separate_secret(transport):
    # AI에는 사용자 정보나 쿠키 없이 사실과 문항 수만 전달한다.
    state, requests, _ = transport
    state["body"] = {"questions": []}
    ai = AiGenerateClient(InternalHttp("http://ai:8000", "X-Test-Service", "ai-secret", ai=True))
    with pytest.raises(ValueError):
        asyncio.run(ai.generate(FakeFacts().data))
    request = requests[0]
    assert request.method == "POST"
    assert request.url.path == "/internal/quiz/generate"
    assert set(json.loads(request.content)) == {"facts", "count"}
    assert "cookie" not in request.headers
    assert request.headers["X-Test-Service"] == "ai-secret"
    assert request.extensions["timeout"]["read"] == 90.0


@pytest.mark.parametrize(
    "status,expected,code",
    [
        (401, 401, "AUTH_REQUIRED"),
        (500, 503, "UPSTREAM_UNAVAILABLE"),
        (503, 503, "UPSTREAM_UNAVAILABLE"),
        (403, 502, "UPSTREAM_ERROR"),
        (302, 502, "UPSTREAM_ERROR"),
    ],
)
def test_auth_http_errors_sanitized(transport, status, expected, code):
    # Web 원문이나 내부 인증 실패 내용을 사용자에게 노출하지 않는다.
    state, requests, _ = transport
    state.update(status=status, body={"private": "sensitive detail"})
    with pytest.raises(ApiError) as error:
        asyncio.run(WebAuthClient(web()).validate("session"))
    assert error.value.status == expected
    assert error.value.code == code
    assert "sensitive" not in error.value.message
    assert len(requests) == 1


@pytest.mark.parametrize("failure", [httpx2.ConnectError, httpx2.ReadTimeout])
@pytest.mark.parametrize("ai", [False, True])
def test_network_failure_is_unavailable(transport, failure, ai):
    # 네트워크와 읽기 시간 초과 모두 서비스별 503으로 변환한다.
    transport[0]["error"] = failure
    http = InternalHttp("http://service:8000", "X-Test", "secret", ai=ai)
    with pytest.raises(ApiError) as error:
        asyncio.run(http.request("GET", "/internal/test"))
    assert error.value.status == 503
    assert error.value.code == ("AI_UNAVAILABLE" if ai else "UPSTREAM_UNAVAILABLE")


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"user_id": "invalid", "onboarding_completed": True},
        {"user_id": str(uuid4()), "onboarding_completed": "false"},
    ],
)
def test_auth_malformed_response(transport, body):
    # 잘못된 사용자 또는 문자열 온보딩 값으로 인증이 통과하지 않는다.
    transport[0]["body"] = body
    with pytest.raises(ApiError) as error:
        asyncio.run(WebAuthClient(web()).validate("session"))
    assert error.value.status == 502


def test_facts_malformed_response(transport):
    # 검증 사실이 부족하면 모델 호출 전에 오류를 반환한다.
    transport[0]["body"] = {"facts": []}
    with pytest.raises(ApiError) as error:
        asyncio.run(WebFactsClient(web()).fetch(CreateSession(mode="all")))
    assert error.value.status == 502


def test_invalid_json_generate_retriable(transport):
    # JSON이 아닌 생성 결과도 서비스 재생성 루프로 넘긴다.
    transport[0]["raw"] = b"not-json private detail"
    ai = AiGenerateClient(InternalHttp("http://ai:8000", "X-Test", "secret", ai=True))
    with pytest.raises(ValueError):
        asyncio.run(ai.generate(FakeFacts().data))


def test_ai_http_unavailable(transport):
    # 실제 AI 장애와 검증 실패를 구별해 불필요한 모델 재호출을 막는다.
    transport[0]["status"] = 503
    ai = AiGenerateClient(InternalHttp("http://ai:8000", "X-Test", "secret", ai=True))
    with pytest.raises(ApiError) as error:
        asyncio.run(ai.generate(FakeFacts().data))
    assert error.value.code == "AI_UNAVAILABLE"
    assert len(transport[1]) == 1


@pytest.mark.parametrize("header,token", [("X-Test", ""), ("", "secret")])
def test_missing_secret_never_sends_request(transport, header, token):
    # 미확정 설정이 비어 있으면 인증 없이 내부 호출하지 않는다.
    with pytest.raises(ApiError) as error:
        asyncio.run(InternalHttp("http://web:8000", header, token).request("GET", "/internal/test"))
    assert error.value.status == 503
    assert not transport[1]


def test_proposed_settings_select_clients():
    # 헤더와 비밀값의 이름 변경은 코드 수정 없이 설정으로 반영한다.
    auth, facts, ai = clients(
        Settings(
            _env_file=None,
            game_internal_auth_header="X-Alternate",
            game_web_internal_token="web",
            game_ai_internal_token="ai",
        )
    )
    assert auth.http is facts.http
    assert auth.http.header == ai.http.header == "X-Alternate"
    assert auth.http.token == "web"
    assert ai.http.token == "ai"


def test_ai_rejected_generation_is_retriable(transport):
    # AI가 자체 검증에 실패한 생성 결과(502)는 장애가 아니라 재생성 대상이다(FGL-10-B).
    transport[0]["status"] = 502
    transport[0]["body"] = {"error": {"code": "UPSTREAM_ERROR"}}
    ai = AiGenerateClient(InternalHttp("http://ai:8000", "X-Test", "secret", ai=True))
    with pytest.raises(ValueError):
        asyncio.run(ai.generate(FakeFacts().data))
    assert len(transport[1]) == 1


def test_web_bad_gateway_stays_unavailable(transport):
    # Web 사실 조회의 502는 기존처럼 일시 장애(503)로 유지한다.
    transport[0]["status"] = 502
    with pytest.raises(ApiError) as error:
        asyncio.run(web().request("GET", "/internal/quiz/facts"))
    assert (error.value.status, error.value.code) == (503, "UPSTREAM_UNAVAILABLE")


def test_watched_facts_send_the_session_cookie_only_then(transport):
    # watched 모드만 Web이 사용자의 관람 기록을 쓰도록 세션 쿠키를 함께 보낸다.
    state, requests, _ = transport
    state["body"] = FakeFacts().data.model_dump()
    facts = WebFactsClient(web())
    asyncio.run(facts.fetch(CreateSession(mode="watched"), "user-session"))
    assert requests[0].headers["cookie"] == "foglio_session=user-session"
    assert dict(requests[0].url.params) == {"mode": "watched", "count": "5"}
    asyncio.run(facts.fetch(CreateSession(mode="all"), "user-session"))
    assert "cookie" not in requests[1].headers


def test_not_enough_watched_reaches_the_user(transport):
    # 사용자가 고칠 수 있는 409는 코드와 문구를 그대로 전달한다.
    state = transport[0]
    state["status"] = 409
    state["body"] = {"error": {"code": "NOT_ENOUGH_WATCHED", "message": "본 영화가 부족해요."}}
    with pytest.raises(ApiError) as error:
        asyncio.run(WebFactsClient(web()).fetch(CreateSession(mode="watched"), "s"))
    assert (error.value.status, error.value.code) == (409, "NOT_ENOUGH_WATCHED")
