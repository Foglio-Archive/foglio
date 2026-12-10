"""FGL-10-B: POST /api/ai/taste (revision-aware analysis, verified recommendations)."""

import json
import threading

import pytest

from app.clients.bedrock import BedrockError
from app.clients.web import WebError
from app.core.config import settings
from app.services import taste
from tests.conftest import SESSION, candidate, final, wait_for

REV = "rev-2026"


def report(watched=6, year=None) -> dict:
    return {
        "year": year, "available_years": [2025, 2026], "watched_count": watched,
        "runtime_minutes": 812, "runtime_known_count": watched, "genre_count": 3,
        "genre_occurrences": 10,
        "genres": [{"id": 878, "name": "SF", "count": 5, "percentage": 50.0},
                   {"id": 18, "name": "드라마", "count": 3, "percentage": 30.0},
                   {"id": 53, "name": "스릴러", "count": 2, "percentage": 20.0}
                   ][: 3 if watched else 0],
        "monthly": [{"month": "2026-11", "count": watched}] if watched else [],
        "top_artists": [{"id": 525, "name": "크리스토퍼 놀란", "original_name": None,
                         "profile_path": None, "roles": ["director"], "watched_count": 2}],
    }  # fmt: skip


def ctx(revision=REV, watched=6, watched_ids=(155, 27205), year=None) -> dict:
    return {
        "revision": revision,
        "preferences": {"genre_ids": [878, 12], "provider_codes": ["netflix"]},
        "watched_movie_ids": list(watched_ids), "high_rated_movie_ids": [155],
        "report": report(watched, year),
    }  # fmt: skip


INTERPRETATION = "우주와 미래를 다룬 SF를 즐겨 보고, 여운이 남는 드라마도 꾸준히 찾는 편이에요."


def answer(summary=INTERPRETATION, picks=(1, 2, 3)):
    recs = [{"movie_id": m, "reason_code": "genre_match"} for m in picks]
    return final({"summary": summary, "recommendations": recs})


@pytest.fixture
def setup(web, model):
    web.contexts[SESSION] = ctx()
    web.lists["discover"] = [candidate(i, genres=(878,)) for i in (1, 2, 3, 4)]
    model.script = [answer()]
    return web


def post(client, body=None, **headers):
    return client.post("/api/ai/taste", json=body or {"year": None, "report_revision": REV},
                       headers=headers)  # fmt: skip


def test_analysis(client, setup, model):
    res = post(client)
    assert res.status_code == 200 and res.headers["Cache-Control"] == "no-store"
    body = res.json()
    assert body["report_revision"] == REV
    # Numbers come from the server's template; the model adds a digit-free interpretation.
    assert body["summary"] == f"{taste.template_summary(ctx(), None)} {INTERPRETATION}"
    assert [r["id"] for r in body["recommendations"]] == [1, 2, 3]
    first = body["recommendations"][0]
    assert first == {**candidate(1, genres=(878,))["movie"],
                     "reason": "많이 본 SF 장르와 이어지는 작품이에요."}  # fmt: skip
    assert model.options == [{"temperature": 0.3, "max_tokens": 1024}]
    assert model.calls[0][2] is None  # no tools
    sent = json.loads(model.calls[0][0][0]["content"][0]["text"])
    assert sent["watched_count"] == 6 and sent["small_sample"] is False
    assert [c["movie_id"] for c in sent["candidates"]] == [1, 2, 3, 4]
    contexts = [c for c in setup.calls if c[0] == "context"]
    assert len(contexts) == 2  # before and right before answering


def test_no_watch_history(client, setup, model):
    setup.contexts[SESSION] = ctx(watched=0)
    res = post(client)
    assert (res.status_code, res.json()["error"]["code"]) == (409, "NO_WATCH_HISTORY")
    assert model.calls == []


def test_stale_revision(client, setup, model):
    res = post(client, {"year": None, "report_revision": "old"})
    assert (res.status_code, res.json()["error"]["code"]) == (409, "REPORT_CHANGED")
    assert model.calls == [] and setup.queries() == []


def test_revision_changes_during_the_analysis(client, setup, model):
    setup.contexts[SESSION] = [ctx(), ctx(revision="rev-after-a-new-record")]
    res = post(client)
    assert (res.status_code, res.json()["error"]["code"]) == (409, "REPORT_CHANGED")
    assert len(model.calls) == 1  # the finished analysis is dropped, not mixed with new data


def test_yearly_report_excludes_the_whole_history(client, setup, model):
    setup.contexts[SESSION] = ctx(year=2026, watched_ids=(1, 155))  # 1: watched in 2025
    res = post(client, {"year": 2026, "report_revision": REV})
    assert res.status_code == 200
    assert {c[2]["year"] for c in setup.calls if c[0] == "context"} == {2026}
    assert [r["id"] for r in res.json()["recommendations"]] == [2, 3]
    sent = json.loads(model.calls[0][0][0]["content"][0]["text"])
    assert sent["period"] == "2026년" and 1 not in [c["movie_id"] for c in sent["candidates"]]


def test_small_sample_is_always_said(client, setup, model):
    setup.contexts[SESSION] = ctx(watched=3)
    model.script = [answer(summary="우주 이야기를 좋아하는 편으로 보여요.")]
    body = post(client).json()
    assert taste.SMALL_NOTE in body["summary"] and "3편" in body["summary"]
    assert json.loads(model.calls[0][0][0]["content"][0]["text"])["small_sample"] is True


@pytest.mark.parametrize(
    "summary",
    ["SF를 7회나 봤어요. 정말 많이 봤어요.", "총 13시간 33분 동안 영화를 봤어요.",
     "SF 비율이 55%예요.", "러닝타임 812분은 실제 시청 시간이에요.", "", "짧음",
     "로맨스 영화를 특히 좋아하는 편이에요.", "관람 시간이 꽤 긴 편이에요.",
     "SF를 25%나 봤어요.", "크리스트퍼 놀란 감독의 작품을 좋아해요.",
     "SF를 즐겨 보는 것으로 보입니다.", "SF를 좋아해요. 드라마도 봐요. 스릴러도 봐요."],
    ids=["wrong-count", "computed-hours", "wrong-percent", "watch-time", "empty", "short",
         "genre-not-in-report", "time-wording", "real-number-wrong-pair", "people",
         "formal-ending", "three-sentences"],
)  # fmt: skip
def test_unverified_numbers_fall_back_to_the_template(client, setup, model, summary):
    model.script = [answer(summary=summary)]
    body = post(client).json()
    assert body["summary"] == taste.template_summary(ctx(), None)
    assert body["summary"] == (
        "지금까지 6편을 기록했고, 가장 많이 본 장르는 SF(5회), 드라마(3회)예요. "
        "가장 자주 만난 영화인은 크리스토퍼 놀란(2편)이에요."
    )


def test_only_verified_candidates_are_recommended(client, setup, model):
    setup.lists["discover"] = [
        candidate(1), candidate(2, recommendable=False), candidate(3, watched=True),
        candidate(155), candidate(4), candidate(5), candidate(6),
    ]  # fmt: skip
    model.script = [answer(picks=(999, 2, 3, 155, 1, 1, 4, 5, 6))]
    body = post(client).json()
    assert [r["id"] for r in body["recommendations"]] == [1, 4, 5]  # at most 3
    sent = json.loads(model.calls[0][0][0]["content"][0]["text"])
    assert [c["movie_id"] for c in sent["candidates"]] == [1, 4, 5, 6]  # R5, unwatched only


def test_no_candidates_is_a_normal_empty_list(client, setup, model):
    setup.lists["discover"] = [candidate(1, recommendable=False)]
    model.script = [answer(picks=())]
    res = post(client)
    assert res.status_code == 200 and res.json()["recommendations"] == []


def test_candidate_outage_is_an_error(client, setup, model):
    setup.fail["discover"] = WebError(503, "UPSTREAM_UNAVAILABLE")
    res = post(client)
    assert (res.status_code, res.json()["error"]["code"]) == (503, "UPSTREAM_UNAVAILABLE")
    assert model.calls == []


def test_partial_candidate_outage(client, setup, model):
    calls = {"n": 0}  # the first of the two discover lookups fails, the second answers
    real = setup.query

    def flaky(session, rid, deadline, body):
        calls["n"] += 1
        if calls["n"] == 1:
            setup.calls.append(("query", session, body))
            raise WebError(503, "UPSTREAM_UNAVAILABLE")
        return real(session, rid, deadline, body)

    setup.query = flaky
    res = post(client)
    assert res.status_code == 200 and [r["id"] for r in res.json()["recommendations"]] == [1, 2, 3]


@pytest.mark.parametrize("text", ["분석했어요", "{broken", '{"summary": 3}'])
def test_unusable_model_output(client, setup, model, text):
    model.script = [final(text)]
    res = post(client)
    assert (res.status_code, res.json()["error"]["code"]) == (502, "UPSTREAM_ERROR")


def test_bedrock_and_web_outages(client, setup, model):
    model.script = [BedrockError("AccessDeniedException")]
    assert post(client).json()["error"]["code"] == "AI_UNAVAILABLE"
    setup.fail["context"] = WebError(503, "UPSTREAM_UNAVAILABLE")
    res = post(client)
    assert (res.status_code, res.json()["error"]["code"]) == (503, "UPSTREAM_UNAVAILABLE")


@pytest.mark.parametrize(
    "case,status,code",
    [("no-cookie", 401, "AUTH_REQUIRED"), ("onboarding", 409, "ONBOARDING_REQUIRED"),
     ("origin", 403, "CSRF_REJECTED"), ("extra", 422, "VALIDATION_ERROR"),
     ("year", 422, "VALIDATION_ERROR"), ("no-revision", 422, "VALIDATION_ERROR")],
)  # fmt: skip
def test_request_checks(client, setup, model, case, status, code):
    body = {"year": None, "report_revision": REV}
    if case == "no-cookie":
        client.cookies.clear()
    elif case == "onboarding":
        setup.users[SESSION]["onboarding_completed"] = False
    elif case == "origin":
        client.headers["Origin"] = "https://evil.example"
    elif case == "extra":
        body["user_id"] = "someone-else"
    elif case == "year":
        body["year"] = 1800
    else:
        body.pop("report_revision")
    res = post(client, body)
    assert (res.status_code, res.json()["error"]["code"]) == (status, code)
    assert model.calls == []


def test_users_are_isolated(client, setup, model):
    setup.users["sess-b"] = {"user_id": "user-b", "onboarding_completed": True}
    setup.contexts["sess-b"] = ctx(revision="rev-b", watched_ids=(1, 2, 3))
    client.cookies.set("foglio_session", "sess-b")
    model.script = [answer(picks=(1, 2, 3, 4))]
    res = post(client, {"year": None, "report_revision": "rev-b"})
    assert [r["id"] for r in res.json()["recommendations"]] == [4]  # B's history, not A's
    assert {s for _, s, _ in setup.calls} == {"sess-b"}
    sent = model.calls[0][0][0]["content"][0]["text"]
    for private in ("sess-b", "user-b", "rev-b", "netflix", "@"):
        assert private not in sent  # no cookie, id, revision or subscriptions to the model


def test_shares_the_per_user_limit_with_chat(client, setup, model, limiter):
    limiter.per_minute = 1
    assert post(client).status_code == 200
    res = post(client)
    assert (res.status_code, res.json()["error"]["code"]) == (429, "RATE_LIMITED")
    assert int(res.headers["Retry-After"]) >= 1


def test_deadline_keeps_the_slot_until_the_call_ends(client, setup, model, limiter, monkeypatch):
    monkeypatch.setattr(settings, "kino_deadline_seconds", 3.3)
    gate = threading.Event()

    def slow(_):
        gate.wait(10)
        return answer()

    model.script = [slow]
    res = post(client)
    assert (res.status_code, res.json()["error"]["code"]) == (503, "AI_UNAVAILABLE")
    assert limiter.sizes()[1:] == (1, 1)
    gate.set()
    wait_for(lambda: limiter.sizes()[1:] == (0, 0))
    assert len([c for c in setup.calls if c[0] == "context"]) == 1  # no read after the deadline


def test_interpretation_gets_a_final_period(client, setup, model):
    model.script = [answer(summary="드라마와 스릴러를 주로 보는 편이에요")]
    assert post(client).json()["summary"].endswith("주로 보는 편이에요.")
