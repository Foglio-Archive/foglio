"""FGL-04: /api/me, settings, onboarding and catalog."""

from concurrent.futures import ThreadPoolExecutor

from app.core.db import SessionLocal
from app.models import User
from tests.conftest import new_client, onboard, register

USER_KEYS = {"id", "email", "nickname", "avatar_id", "created_at", "onboarding_completed"}


def test_me_requires_session(client):
    for method, path in [
        ("get", "/api/me"),
        ("get", "/api/me/settings"),
        ("get", "/api/catalog/genres"),
        ("get", "/api/catalog/providers"),
    ]:
        res = getattr(client, method)(path)
        assert res.status_code == 401 and res.json()["error"]["code"] == "AUTH_REQUIRED"
    res = client.patch("/api/me", json={"nickname": "새이름"})
    assert res.status_code == 401


def test_me_returns_user_dto_only(client, mail):
    register(client, mail)
    body = client.get("/api/me").json()
    assert set(body) == USER_KEYS


def test_not_onboarded_user_access(client, mail):
    register(client, mail)
    assert client.get("/api/me").status_code == 200
    assert client.get("/api/me/settings").json() == {
        "provider_codes": [],
        "genre_ids": [],
        "onboarding_completed": False,
    }
    assert client.get("/api/catalog/genres").status_code == 200
    assert client.get("/api/catalog/providers").status_code == 200
    blocked = [
        client.patch("/api/me", json={"nickname": "새이름"}),
        client.put(
            "/api/me/settings",
            json={"nickname": "새이름", "avatar_id": 2, "provider_codes": [], "genre_ids": []},
        ),
        client.put("/api/me/settings/providers", json={"provider_codes": []}),
    ]
    for res in blocked:
        assert res.status_code == 409 and res.json()["error"]["code"] == "ONBOARDING_REQUIRED"
    assert client.post("/api/auth/logout").status_code == 204


def test_onboarding_complete_and_idempotency(client, mail):
    register(client, mail)
    body = onboard(client, providers=("tving", "netflix"), genres=(35, 28))
    assert set(body) == {"user", "settings"}
    assert body["user"]["onboarding_completed"] is True
    assert body["settings"] == {
        "provider_codes": ["netflix", "tving"],  # catalog order
        "genre_ids": [28, 35],
        "onboarding_completed": True,
    }
    # Same data again (any order): current state. Different data: conflict.
    assert onboard(client, providers=("netflix", "tving"), genres=(28, 35)) == body
    res = client.post(
        "/api/me/onboarding/complete", json={"provider_codes": ["wavve"], "genre_ids": [28]}
    )
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "ONBOARDING_ALREADY_COMPLETED"


def test_onboarding_allows_empty_preferences(client, mail):
    register(client, mail)
    body = onboard(client, providers=(), genres=())
    assert body["settings"]["provider_codes"] == [] and body["settings"]["genre_ids"] == []


def test_onboarding_rejects_invalid_items_atomically(client, mail):
    register(client, mail)
    cases = [
        ({"provider_codes": ["netflix", "nope"], "genre_ids": [28]}, "provider_codes"),
        ({"provider_codes": ["netflix"], "genre_ids": [28, 999999]}, "genre_ids"),
        ({"provider_codes": ["netflix", "netflix"], "genre_ids": []}, "provider_codes"),
        ({"provider_codes": [], "genre_ids": [28, 28]}, "genre_ids"),
        ({"provider_codes": [], "genre_ids": ["28"]}, "genre_ids.0"),
        ({"provider_codes": [], "genre_ids": [28.0]}, "genre_ids.0"),
    ]
    for body, field in cases:
        res = client.post("/api/me/onboarding/complete", json=body)
        assert res.status_code == 422, body
        assert field in res.json()["error"]["fields"], res.json()
    assert client.get("/api/me/settings").json()["onboarding_completed"] is False
    assert client.get("/api/me/settings").json()["provider_codes"] == []


def test_concurrent_onboarding_with_different_data(mail):
    c = new_client()
    register(c, mail)
    bodies = [
        {"provider_codes": ["netflix"], "genre_ids": [28]},
        {"provider_codes": ["wavve"], "genre_ids": [35]},
    ]
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(lambda b: c.post("/api/me/onboarding/complete", json=b).status_code, bodies)
        )
    assert sorted(results) == [200, 409]


def test_patch_me(client, mail):
    register(client, mail)
    onboard(client)
    res = client.patch("/api/me", json={"nickname": "  새이름 ", "avatar_id": 8})
    assert res.status_code == 200
    assert (res.json()["nickname"], res.json()["avatar_id"]) == ("새이름", 8)
    res = client.patch("/api/me", json={"avatar_id": 3})
    assert (res.json()["nickname"], res.json()["avatar_id"]) == ("새이름", 3)
    assert client.patch("/api/me", json={}).json()["avatar_id"] == 3


def test_patch_me_rejects_bad_values(client, mail):
    user = register(client, mail)
    onboard(client)
    for body in [
        {"avatar_id": "2"},
        {"avatar_id": 2.0},
        {"avatar_id": True},
        {"avatar_id": 0},
        {"avatar_id": 9},
        {"avatar_id": None},
        {"nickname": "a"},
        {"nickname": "가" * 21},
        {"nickname": None},
        {"user_id": "someone-else"},
        {"email": "x@example.com"},
    ]:
        res = client.patch("/api/me", json=body)
        assert res.status_code == 422, body
    with SessionLocal() as db:
        row = db.get(User, user["id"])
    assert (row.nickname, row.avatar_id) == ("테스터", 1)


def test_put_settings_atomic(client, mail):
    register(client, mail)
    onboard(client, providers=("netflix",), genres=(28,))
    ok = client.put(
        "/api/me/settings",
        json={"nickname": "설정", "avatar_id": 4, "provider_codes": ["wavve"], "genre_ids": [35]},
    )
    assert ok.status_code == 200
    assert ok.json()["user"]["nickname"] == "설정"
    assert ok.json()["settings"]["provider_codes"] == ["wavve"]
    bad = client.put(
        "/api/me/settings",
        json={"nickname": "실패", "avatar_id": 5, "provider_codes": ["nope"], "genre_ids": [28]},
    )
    assert bad.status_code == 422
    after = client.get("/api/me").json()
    assert (after["nickname"], after["avatar_id"]) == ("설정", 4)
    assert client.get("/api/me/settings").json()["genre_ids"] == [35]
    missing = client.put("/api/me/settings", json={"nickname": "설정", "avatar_id": 4})
    assert missing.status_code == 422


def test_put_providers_only_changes_providers(client, mail):
    register(client, mail)
    onboard(client, providers=("netflix",), genres=(28, 35))
    res = client.put("/api/me/settings/providers", json={"provider_codes": ["tving", "wavve"]})
    assert res.status_code == 200
    assert res.json() == {
        "provider_codes": ["wavve", "tving"],
        "genre_ids": [28, 35],
        "onboarding_completed": True,
    }
    res = client.put("/api/me/settings/providers", json={"provider_codes": []})
    assert res.json()["provider_codes"] == [] and res.json()["genre_ids"] == [28, 35]
    bad = client.put("/api/me/settings/providers", json={"provider_codes": ["tving", "x"]})
    assert bad.status_code == 422


def test_users_do_not_see_each_others_settings(mail):
    a, b = new_client(), new_client()
    register(a, mail)
    register(b, mail)
    onboard(a, providers=("netflix",), genres=(28,))
    assert b.get("/api/me/settings").json()["provider_codes"] == []


def test_catalog(client, mail):
    register(client, mail)
    genres = client.get("/api/catalog/genres").json()
    assert len(genres) == 19
    assert {"id": 28, "name": "액션"} in genres
    assert all(set(g) == {"id", "name"} for g in genres)
    providers = client.get("/api/catalog/providers").json()
    assert len(providers) == 8
    assert providers[0] == {
        "code": "netflix",
        "name": "넷플릭스",
        "tmdb_provider_ids": [],
        "logo_url": None,
        "available_for_filter": False,
    }
