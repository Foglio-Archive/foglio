from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app

BASE = "/api/game/quiz/sessions"
ORIGIN = "http://localhost:3000"
SID = uuid4()


@pytest.fixture
def client():
    # 출처 검사는 인증보다 먼저 실행되므로 쿠키 없이도 거부 여부를 확인할 수 있다.
    with TestClient(app) as c:
        yield c


def test_missing_origin_rejected(client):
    # Origin과 Referer가 모두 없으면 403이다.
    res = client.post(BASE, json={"mode": "all"})
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "CSRF_REJECTED"


def test_wrong_origin_rejected(client):
    res = client.post(BASE, json={"mode": "all"}, headers={"Origin": "https://evil.example"})
    assert res.status_code == 403
    assert res.json()["error"]["message"] == "허용되지 않은 요청 출처입니다."


@pytest.mark.parametrize(
    ("method", "path"),
    [("post", BASE), ("post", f"{BASE}/{SID}/answers"), ("delete", f"{BASE}/{SID}")],
)
def test_all_mutating_routes_checked(client, method, path):
    # 변경 요청 세 경로 모두 출처 검사를 거친다.
    res = getattr(client, method)(path, headers={"Origin": "https://evil.example"})
    assert res.status_code == 403


def test_correct_origin_passes_origin_check(client):
    # 출처 검사를 통과하면 다음 단계인 인증에서 401이 나온다.
    res = client.post(BASE, json={"mode": "all"}, headers={"Origin": ORIGIN})
    assert res.status_code == 401


def test_referer_fallback(client):
    res = client.post(BASE, json={"mode": "all"}, headers={"Referer": f"{ORIGIN}/game"})
    assert res.status_code == 401
    res = client.post(BASE, json={"mode": "all"}, headers={"Referer": "https://evil.example/x"})
    assert res.status_code == 403


def test_wrong_content_type_with_body(client):
    res = client.post(
        BASE, content='{"mode":"all"}', headers={"Origin": ORIGIN, "Content-Type": "text/plain"}
    )
    assert res.status_code == 415
    assert res.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_bodyless_delete_not_rejected_for_content_type(client):
    res = client.delete(f"{BASE}/{SID}", headers={"Origin": ORIGIN})
    assert res.status_code == 401


def test_get_unaffected(client):
    # GET은 Origin 없이도 출처 검사에 걸리지 않는다.
    res = client.get(f"{BASE}/{SID}/result")
    assert res.status_code == 401
