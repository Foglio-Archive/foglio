"""FGL-10-B: POST /api/ai/taste (revision-aware analysis, verified recommendations)."""

import json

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


def answer(code="genre_concentration", genre_ids=(878,), picks=(1, 2, 3), **extra):
    recs = [{"movie_id": m, "reason_code": "genre_match"} for m in picks]
    interpretation = {"code": code, "genre_ids": list(genre_ids)} if code else None
    return final({"interpretation": interpretation, "recommendations": recs, **extra})


def genres(*rows, watched=6) -> dict:
    """A report with the given (id, name, count) genres (count = films with that genre)."""
    base = ctx()
    total = sum(n for _, _, n in rows)
    base["report"] |= {
        "watched_count": watched, "genre_count": len(rows), "genre_occurrences": total,
        "genres": [{"id": g, "name": name, "count": n, "percentage": round(n * 100 / total, 2)}
                   for g, name, n in rows],
    }  # fmt: skip
    return base


CONCENTRATION = "특히 SF 장르 작품을 자주 보는 편이에요."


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
    # Every sentence is the server's: report facts, then the one interpretation it allows.
    assert body["summary"] == f"{taste.template_summary(ctx(), None)} {CONCENTRATION}"
    assert [r["id"] for r in body["recommendations"]] == [1, 2, 3]
    first = body["recommendations"][0]
    assert first == {**candidate(1, genres=(878,))["movie"],
                     "reason": "많이 본 SF 장르와 이어지는 작품이에요."}  # fmt: skip
    assert model.options == [{"feature": "taste", "temperature": 0.3, "max_tokens": 1024}]
    assert model.calls[0][2] is None  # no tools
    sent = json.loads(model.calls[0][0][0]["content"][0]["text"])
    assert sent["watched_count"] == 6 and sent["small_sample"] is False
    assert [c["movie_id"] for c in sent["candidates"]] == [1, 2, 3, 4]
    assert sent["interpretations"] == [
        {"code": "genre_concentration", "genre_ids": [878]},
        {"code": "preference_overlap", "genre_ids": [878]},
        {"code": "none", "genre_ids": []},
    ]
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


def test_small_sample_is_always_said(client, setup, model):  # P-06
    setup.contexts[SESSION] = ctx(watched=3)
    model.script = [answer()]  # concentration is not allowed for 1~4 films
    body = post(client).json()
    assert body["summary"] == taste.template_summary(ctx(watched=3), None)
    assert taste.SMALL_NOTE in body["summary"] and "3편" in body["summary"]
    sent = json.loads(model.calls[0][0][0]["content"][0]["text"])
    assert sent["small_sample"] is True and sent["interpretations"] == [
        {"code": "none", "genre_ids": []}
    ]


def interpreted(client, setup, model, report, pick, prefs=(878, 12)):
    report["preferences"]["genre_ids"] = list(prefs)
    setup.contexts[SESSION] = report
    model.script = [answer(*pick)]
    body = post(client).json()
    base = taste.template_summary(report, None)
    assert body["summary"].startswith(base)
    return body["summary"][len(base) :].strip()


def test_concentration_on_the_real_top_genre(client, setup, model):  # P-01
    report = genres((80, "범죄", 5), (28, "액션", 1), watched=6)
    said = interpreted(client, setup, model, report, ("genre_concentration", (80,)), prefs=())
    assert said == "특히 범죄 장르 작품을 자주 보는 편이에요."


@pytest.mark.parametrize(
    "rows,pick",
    [(((80, "범죄", 5), (28, "액션", 1)), ("genre_concentration", (28,))),
     (((80, "범죄", 3), (28, "액션", 3), (18, "드라마", 1)), ("genre_concentration", (80,))),
     (((80, "범죄", 2), (28, "액션", 1)), ("genre_concentration", (80,)))],
    ids=["not-the-top", "tied-top", "below-half"],
)  # fmt: skip
def test_concentration_needs_a_clear_single_top(client, setup, model, rows, pick):  # P-02, P-03
    said = interpreted(client, setup, model, genres(*rows, watched=6), pick, prefs=())
    assert said == ""


def test_diversity_needs_many_genres_and_no_leader(client, setup, model):  # P-04
    spread = genres((80, "범죄", 2), (28, "액션", 2), (18, "드라마", 2), (35, "코미디", 2),
                    (27, "공포", 2), watched=6)  # fmt: skip
    said = interpreted(client, setup, model, spread, ("genre_diversity", ()), prefs=())
    assert said == "한 장르에 치우치지 않고 여러 장르를 고르게 보는 편이에요."
    narrow = genres((80, "범죄", 5), (28, "액션", 2), (18, "드라마", 1), (35, "코미디", 1),
                    (27, "공포", 1), watched=6)  # fmt: skip
    assert interpreted(client, setup, model, narrow, ("genre_diversity", ()), prefs=()) == ""
    few = genres((80, "범죄", 2), (28, "액션", 2), (18, "드라마", 2), watched=6)
    assert interpreted(client, setup, model, few, ("genre_diversity", ()), prefs=()) == ""


def test_preferences_are_not_watch_counts(client, setup, model):  # P-05
    report = genres((80, "범죄", 5), (28, "액션", 2), (10749, "로맨스", 1), watched=6)
    overlap = interpreted(client, setup, model, report, ("preference_overlap", (10749,)),
                          prefs=(10749,))  # fmt: skip
    assert overlap == ""  # set as preferred, yet watched once: not "often watched"
    said = interpreted(client, setup, model, genres((80, "범죄", 5), (28, "액션", 2),
                                                    (10749, "로맨스", 1), watched=6),
                       ("preference_difference", (10749,)), prefs=(10749,))  # fmt: skip
    assert said == "설정한 선호 장르는 로맨스이지만, 실제 기록에서는 범죄 장르를 더 많이 봤어요."
    said = interpreted(client, setup, model, genres((80, "범죄", 5), (28, "액션", 3), watched=6),
                       ("preference_overlap", (28,)), prefs=(28,))  # fmt: skip
    assert said == "설정한 선호 장르인 액션 작품을 실제로도 자주 보는 편이에요."
    said = interpreted(client, setup, model, genres((80, "범죄", 5), (28, "액션", 3), watched=6),
                       ("preference_difference", (28,)), prefs=(28,))  # fmt: skip
    assert said == ""  # 액션 is often watched: no "difference"


@pytest.mark.parametrize(
    "interpretation",
    [{"code": "genre_concentration", "genre_ids": [99999]},
     {"code": "genre_concentration", "genre_ids": [18]},
     {"code": "personality", "genre_ids": []},
     {"code": "genre_concentration", "genre_ids": [878], "text": "자유 문장"},
     {"code": "genre_concentration", "genre_ids": [878, 18, 53]},
     "SF를 즐겨 보는 성격이에요.", 5, None],
    ids=["unknown-genre", "not-allowed-genre", "unknown-code", "extra-text", "too-many-ids",
         "free-text", "number", "missing"],
)  # fmt: skip
def test_unusable_interpretations_are_dropped(client, setup, model, interpretation):  # P-07..P-11
    model.script = [final({"interpretation": interpretation, "summary": "모델 원문 RAW-TEXT",
                           "recommendations": [{"movie_id": 1}, {"movie_id": 2}]})]  # fmt: skip
    res = post(client)
    body = res.json()
    assert res.status_code == 200
    assert body["summary"] == taste.template_summary(ctx(), None)  # P-10
    assert "RAW-TEXT" not in res.text and "자유 문장" not in res.text  # P-09
    assert [r["id"] for r in body["recommendations"]] == [1, 2]  # P-11


def test_numbers_and_people_are_the_reports(client, setup, model):  # P-12
    report = ctx()
    report["report"]["top_artists"].append(
        {"id": 526, "name": "드니 빌뇌브", "original_name": None, "profile_path": None,
         "roles": ["director"], "watched_count": 2})  # fmt: skip
    setup.contexts[SESSION] = report
    body = post(client).json()
    assert body["summary"].startswith(
        "지금까지 6편을 기록했고, 가장 많이 본 장르는 SF(5회), 드라마(3회)예요. "
        "가장 자주 만난 영화인은 크리스토퍼 놀란, 드니 빌뇌브(각 2편)이에요."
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


@pytest.mark.parametrize("text", ["분석했어요", "{broken", '{"recommendations": "x"}'])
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


def test_deadline_keeps_the_slot_until_the_call_ends(
    events, client, setup, model, limiter, monkeypatch
):
    monkeypatch.setattr(settings, "kino_deadline_seconds", 3.3)
    gate = events()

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


def test_bare_or_broken_recommendation_items(client, setup, model):
    # Seen live: the model wrote ["1", "2"] instead of objects. Valid ids still count; a bad
    # item is skipped, not the whole analysis.
    model.script = [
        final(
            {
                "interpretation": {"code": "none", "genre_ids": []},
                "recommendations": ["1", 2, {"movie_id": "3"}, {"x": 1}, "a"],
            }
        )
    ]
    res = post(client)
    assert res.status_code == 200 and [r["id"] for r in res.json()["recommendations"]] == [1, 2, 3]


def test_reasons_differ_only_by_real_data():  # FGL-09-B-R3
    report = genres((878, "SF", 5), (12, "모험", 3), (18, "드라마", 2))
    movies = [{"genre_ids": [878, 12], "release_year": 2024},
              {"genre_ids": [878], "release_year": 2026},
              {"genre_ids": [878], "release_year": 2021},
              {"genre_ids": [878], "release_year": None}]  # fmt: skip
    assert taste.reasons(movies, report) == [
        "많이 본 SF·모험 장르와 이어지는 작품이에요.",
        "많이 본 SF 장르와 이어지는 작품이에요.",
        "많이 본 SF 장르와 이어지는 2021년 작품이에요.",  # same genre again: its own year
        "많이 본 SF 장르와 이어지는 작품이에요.",  # no year to add: the same sentence stays
    ]
