"""R1-04: an outage is never reported as "nothing found" (FGL-05/06 rule).

Nothing verified because Web/TMDB failed -> SSE error UPSTREAM_UNAVAILABLE (retryable).
Some lookups failed -> only verified results, with a short note. A real empty result or a
real 404 -> the normal answer."""

import threading
import time

import pytest

from app.clients.bedrock import BedrockError
from app.clients.web import WebClient, WebError
from app.services import orchestrator
from app.services.orchestrator import TEXT, WEB_DOWN, Chat
from tests.conftest import (
    DISNEY,
    NETFLIX,
    SESSION,
    ask,
    candidate,
    cards,
    context,
    final,
    text_of,
    uses,
)
from tests.test_clients import Pool, Response

DOWN = ("error", {"code": WEB_DOWN[0], "message": WEB_DOWN[1], "retryable": True})
PARTIAL = "일부 영화 정보를 불러오지 못했어"


def pick(*ids, **extra) -> dict:
    picks = [{"movie_id": i, "reason_code": "genre_match"} for i in ids]
    return final({"intent": "recommend", "selected_movies": picks, **extra})


def offers(web, movie_id, *found, status="available"):
    web.offers[movie_id] = {"movie_id": movie_id, "providers": list(found),
                            "providers_status": status}  # fmt: skip


def names(events) -> list[str]:
    return [n for n, _ in events]


@pytest.mark.parametrize("status", [502, 503])
def test_all_lookups_failed_is_an_error(client, model, web, status):
    web.fail["discover"] = WebError(status, "UPSTREAM_ERROR" if status == 502 else "X")
    model.script = [uses(("discover_movies", {})), pick()]
    _, events = ask(client, "추천해줘")
    assert events[-1] == DOWN and "done" not in names(events)


@pytest.mark.parametrize("answer", [final("설명 문장"), final({"intent": "movie_info"})])
def test_model_wording_cannot_hide_an_outage(client, model, web, answer):
    web.fail["search"] = WebError(503, "UPSTREAM_UNAVAILABLE")
    model.script = [uses(("search_movies", {"q": "인터스텔라"})), answer, answer]
    _, events = ask(client, "인터스텔라 감독?")
    assert events[-1] == DOWN


def test_normal_empty_search(client, model, web):
    model.script = [uses(("search_movies", {"q": "없는 영화"})),
                    final({"intent": "movie_info", "movie_id": None})]  # fmt: skip
    _, events = ask(client, "없는 영화 감독?")
    assert text_of(events) == TEXT["not_found"] and events[-1][0] == "done"


def test_no_title_passes_the_quality_check(client, model, web):
    web.lists["discover"] = [candidate(1, recommendable=False)]
    model.script = [uses(("discover_movies", {})), pick(1)]
    _, events = ask(client, "추천해줘")
    assert text_of(events) == TEXT["none"] and events[-1][0] == "done"


def test_some_lookups_failed(client, model, web):
    web.lists["discover"] = {1: [candidate(1), candidate(2)], 2: [candidate(3)]}
    web.fail["discover:2"] = WebError(503, "UPSTREAM_UNAVAILABLE")
    offers(web, 1, NETFLIX)
    offers(web, 2, NETFLIX)
    model.script = [uses(("discover_movies", {"page": 1}), ("discover_movies", {"page": 2})),
                    pick(1, 2)]  # fmt: skip
    _, events = ask(client, "추천해줘")
    assert [c["movie"]["id"] for c in cards(events)] == [1, 2]
    assert PARTIAL in text_of(events) and events[-1][0] == "done"


def test_all_ott_checks_failed_is_an_error(client, model, web):
    web.lists["discover"] = [candidate(1), candidate(2)]
    web.fail["providers"] = WebError(503, "UPSTREAM_UNAVAILABLE")
    model.script = [uses(("discover_movies", {})), pick(1, 2)]
    _, events = ask(client, "추천해줘")
    assert events[-1] == DOWN


def test_some_ott_checks_failed(client, model, web):
    web.lists["discover"] = [candidate(1), candidate(2)]
    web.fail["providers:1"] = WebError(503, "UPSTREAM_UNAVAILABLE")
    offers(web, 2, NETFLIX)
    model.script = [uses(("discover_movies", {})), pick(1, 2)]
    _, events = ask(client, "추천해줘")
    assert [c["movie"]["id"] for c in cards(events)] == [2]
    assert "OTT 정보를 확인하지 못해 제외했어" in text_of(events)


def test_titles_without_a_korean_ott_are_a_normal_empty_answer(client, model, web):
    web.lists["discover"] = [candidate(1), candidate(2)]
    offers(web, 1, status="empty")
    offers(web, 2, DISNEY)
    model.script = [uses(("discover_movies", {})), pick(1, 2, only_my_ott=True)]
    _, events = ask(client, "내 OTT에서 추천해줘")
    assert text_of(events) == TEXT["none_my_ott"] and events[-1][0] == "done"


def test_real_404_is_not_found(client, model, web):
    web.lists["search"] = [candidate(5, title="사라진 영화")]  # details answer 404
    model.script = [uses(("search_movies", {"q": "사라진 영화"})),
                    final({"intent": "movie_info", "movie_id": 5})]  # fmt: skip
    _, events = ask(client, "사라진 영화 감독?")
    assert text_of(events) == TEXT["not_found"] and events[-1][0] == "done"


@pytest.mark.parametrize("status", [502, 503])
def test_detail_outage_is_an_error(client, model, web, status):
    web.lists["search"] = [candidate(5)]
    web.fail["detail:5"] = WebError(status, "UPSTREAM_UNAVAILABLE")
    model.script = [uses(("search_movies", {"q": "x"})),
                    final({"intent": "movie_info", "movie_id": 5})]  # fmt: skip
    _, events = ask(client, "감독?")
    assert events[-1] == DOWN


def test_detail_tool_outage_is_not_a_missing_movie(client, model, web):
    web.fail["detail:5"] = WebError(503, "UPSTREAM_UNAVAILABLE")
    model.script = [uses(("get_movie_details", {"movie_id": 5})),
                    final({"intent": "movie_info", "movie_id": 5})]  # fmt: skip
    _, events = ask(client, "5번 영화?")
    assert events[-1] == DOWN


def test_upcoming_outage_is_an_error(client, model, web):
    web.fail["upcoming"] = WebError(503, "UPSTREAM_UNAVAILABLE")
    model.script = [final({"intent": "upcoming"})]
    _, events = ask(client, "곧 개봉하는 영화?")
    assert events[-1] == DOWN


def test_upcoming_partial_and_empty(client, model, web):
    web.upcoming = {"action": "upcoming", "truncated": True, "items": [
        {"movie": candidate(1)["movie"], "kr_release_date": "2099-01-01"}]}  # fmt: skip
    model.script = [final({"intent": "upcoming"})]
    _, events = ask(client, "곧 개봉?")
    assert "「영화 1」" in text_of(events) and "일부 작품의 개봉일을 확인하지 못했어" in text_of(
        events
    )
    web.upcoming = {"action": "upcoming", "truncated": False, "items": []}
    model.script = [final({"intent": "upcoming"})]
    _, events = ask(client, "곧 개봉?")
    assert text_of(events).startswith("지금 확인되는 국내 개봉 예정작이 없어")
    assert events[-1][0] == "done"


def test_bedrock_outage(client, model):
    model.script = [BedrockError("ServiceUnavailableException")]
    _, events = ask(client, "안녕")
    assert events[-1][1]["code"] == "AI_UNAVAILABLE"


def test_retry_after_an_outage(client, model, web):
    web.fail["discover"] = WebError(503, "UPSTREAM_UNAVAILABLE")
    model.script = [uses(("discover_movies", {})), pick(1)]
    _, events = ask(client, "추천해줘")
    assert events[-1] == DOWN
    del web.fail["discover"]
    web.lists["discover"] = [candidate(1)]
    offers(web, 1, NETFLIX)
    model.script = [uses(("discover_movies", {})), pick(1)]
    _, events = ask(client, "추천해줘")
    assert [c["movie"]["id"] for c in cards(events)] == [1] and events[-1][0] == "done"


def test_session_end_is_not_a_recommendation_failure(events, client, model, web):
    web.fail["discover"] = WebError(401, "AUTH_REQUIRED")
    model.script = [uses(("discover_movies", {})), pick()]
    _, events = ask(client, "추천해줘")
    assert events[-1][1]["code"] == "AUTH_REQUIRED" and events[-1][1]["retryable"] is False


def run_over_http(pool, model):
    """The real Web client over a fake HTTP pool: Web's 200/502/503 bodies, not WebError."""
    web = WebClient("http://web:8000", "svc", 5.0)
    web.http = pool
    job = Chat(web, SESSION, "req-http", time.monotonic() + 30, threading.Event())
    return orchestrator.run(job, [{"role": "user", "content": "추천해줘"}])


@pytest.mark.parametrize("status", [502, 503])
def test_http_upstream_status_vs_http_200_empty(model, status):
    ctx = Response(200, context(["netflix"]))
    model.script = [uses(("discover_movies", {})), pick()]
    error = Response(status, {"error": {"code": "UPSTREAM_UNAVAILABLE"}})
    with pytest.raises(orchestrator.ChatFailure) as failed:
        run_over_http(Pool(ctx, error, error), model)
    assert failed.value.code == WEB_DOWN[0]
    model.script = [uses(("discover_movies", {})), pick()]
    empty = Response(200, {"action": "discover", "items": [], "page": 1, "has_next": False})
    assert run_over_http(Pool(ctx, empty), model).text == TEXT["none"]
