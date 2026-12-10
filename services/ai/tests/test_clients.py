"""Bedrock (botocore Stubber: the real request schema, no AWS) and Web (fake urllib3 pool)."""

import json
import time

import boto3
import pytest
from botocore.stub import Stubber

from app.clients import bedrock
from app.clients.web import WebClient, WebError, valid_session
from app.core.config import settings
from app.services.tools import TOOL_CONFIG


@pytest.fixture
def stub(monkeypatch):
    client = boto3.client(
        "bedrock-runtime",
        region_name="ap-northeast-2",
        aws_access_key_id="test",
        aws_secret_access_key="test",
    )
    monkeypatch.setattr(bedrock, "_client", client)
    with Stubber(client) as stubber:
        yield stubber


def test_converse_request_shape(stub):
    messages = [{"role": "user", "content": [{"text": "안녕"}]}]
    system = [{"text": "system"}]
    response = {
        "output": {"message": {"role": "assistant", "content": [{"text": "{}"}]}},
        "stopReason": "end_turn",
        "metrics": {"latencyMs": 10},
        "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2},
    }
    stub.add_response(
        "converse",
        response,
        {
            "modelId": settings.bedrock_model_id,
            "messages": messages,
            "system": system,
            "toolConfig": TOOL_CONFIG,
            "inferenceConfig": {"maxTokens": 1024, "temperature": 0.5},
        },
    )
    assert bedrock.converse(messages, system, TOOL_CONFIG)["stopReason"] == "end_turn"
    stub.assert_no_pending_responses()


def test_converse_errors_keep_only_the_code(stub):
    stub.add_client_error("converse", "AccessDeniedException", "secret detail arn:aws:iam::1")
    with pytest.raises(bedrock.BedrockError) as caught:
        bedrock.converse([{"role": "user", "content": [{"text": "x"}]}], [], TOOL_CONFIG)
    assert str(caught.value) == "AccessDeniedException"


class Response:
    def __init__(self, status, body) -> None:
        self.status, self.data = status, json.dumps(body).encode()


class Pool:
    def __init__(self, *responses) -> None:
        self.responses, self.requests = list(responses), []

    def request(self, method, url, body=None, headers=None, **kw):
        self.requests.append((method, url, body, headers, kw))
        step = self.responses.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


def web_with(*responses, token="svc") -> tuple[WebClient, Pool]:
    client = WebClient("http://web:8000/", token, 5.0)
    client.http = pool = Pool(*responses)
    return client, pool


def test_web_sends_only_the_session_cookie_and_service_token():
    client, pool = web_with(Response(200, {"user_id": "u", "onboarding_completed": True}))
    assert client.validate("sess", "req-1", time.monotonic() + 90)["user_id"] == "u"
    method, url, body, headers, kw = pool.requests[0]
    assert (method, url, body) == ("POST", "http://web:8000/internal/auth/validate", None)
    assert headers == {
        "X-Foglio-AI-Token": "svc",
        "Cookie": "foglio_session=sess",
        "X-Request-ID": "req-1",
        "Accept": "application/json",
    }
    assert kw["redirect"] is False and kw["timeout"].read_timeout <= 5.0


def test_web_errors_and_retry():
    import urllib3

    client, pool = web_with(Response(503, {}), Response(200, {"ok": 1}))
    assert client.context("s", "r", time.monotonic() + 90) == {"ok": 1} and len(pool.requests) == 2
    client, _ = web_with(Response(409, {"error": {"code": "ONBOARDING_REQUIRED"}}))
    with pytest.raises(WebError) as caught:
        client.query("s", "r", time.monotonic() + 90, {"action": "upcoming"})
    assert (caught.value.status, caught.value.code) == (409, "ONBOARDING_REQUIRED")
    down = urllib3.exceptions.NewConnectionError(None, "refused")
    client, pool = web_with(down, down)
    with pytest.raises(WebError) as caught:
        client.context("s", "r", time.monotonic() + 90)
    assert caught.value.status == 503 and len(pool.requests) == 2
    client, pool = web_with(token="")  # unconfigured: refuse rather than call without auth
    with pytest.raises(WebError):
        client.context("s", "r", time.monotonic() + 90)
    assert pool.requests == []
    client, pool = web_with()
    with pytest.raises(WebError):  # no time left before the chat deadline
        client.context("s", "r", time.monotonic())
    assert pool.requests == []


def test_session_values_cannot_inject_headers():
    assert valid_session("V2bQ-x_y.z~")
    for bad in ("", None, "a b", "a;b", "a\r\nX-Evil: 1", "x" * 257, "한글"):
        assert not valid_session(bad)
