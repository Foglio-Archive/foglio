"""R-01..R-22: server-side verification of the model's picks (Notion 06 §6)."""

import pytest

from app.services.orchestrator import TEXT
from tests.conftest import (
    DISNEY,
    NETFLIX,
    SESSION,
    WAVVE_RENT,
    ask,
    candidate,
    cards,
    context,
    facts,
    final,
    offer,
    text_of,
    uses,
)

DISCOVER = uses(("discover_movies", {"genre_ids": [878]}))


def available(web, movie_id: int, *offers, status="available") -> None:
    web.offers[movie_id] = {
        "movie_id": movie_id,
        "providers": list(offers),
        "providers_status": status,
    }


def pick(*ids, reason="genre_match", **extra) -> dict:
    picks = [{"movie_id": i, "reason_code": reason} for i in ids]
    return final({"intent": "recommend", "selected_movies": picks, **extra})


def run(client, model, web, picks, *, candidates, question="추천해줘"):
    web.lists["discover"] = candidates
    model.script = [DISCOVER, picks]
    _, events = ask(client, question)
    assert events[-1][0] == "done"
    return events


def ids(events) -> list[int]:
    return [c["movie"]["id"] for c in cards(events)]


@pytest.fixture
def on_netflix(web):
    for movie_id in range(1, 30):
        available(web, movie_id, NETFLIX)


def test_only_ids_from_this_requests_tools(client, model, web, on_netflix):  # R-01, R-02
    events = run(
        client, model, web, pick(999, 1, 157336, 2), candidates=[candidate(1), candidate(2)]
    )
    assert ids(events) == [1, 2]
    assert not [q for q in web.queries("providers") if q["movie_id"] in (999, 157336)]


def test_watched_is_excluded_unless_asked(client, model, web, on_netflix):  # R-03, R-04
    pool = [candidate(1, watched=True), candidate(2)]
    assert ids(run(client, model, web, pick(1, 2), candidates=pool)) == [2]
    events = run(client, model, web, pick(1, 2, include_watched=True), candidates=pool)
    assert ids(events) == [1, 2]


def test_duplicates_are_removed(client, model, web, on_netflix):  # R-05
    events = run(client, model, web, pick(1, 1, 2, 1), candidates=[candidate(1), candidate(2)])
    assert ids(events) == [1, 2]


def test_my_ott_three_at_most(client, model, web, on_netflix):  # R-06
    events = run(
        client, model, web, pick(*range(1, 7)), candidates=[candidate(i) for i in range(1, 7)]
    )
    assert ids(events) == [1, 2, 3] and {c["category"] for c in cards(events)} == {"my_ott"}
    assert "구독 중인 넷플릭스에서 볼 수 있어." in cards(events)[0]["reason"]


def test_other_ott_two_at_most(client, model, web):  # R-07
    for movie_id in range(1, 6):
        available(web, movie_id, DISNEY)
    events = run(
        client, model, web, pick(*range(1, 6)), candidates=[candidate(i) for i in range(1, 6)]
    )
    assert ids(events) == [1, 2] and {c["category"] for c in cards(events)} == {"other_ott"}
    assert "다른 OTT에서 볼 수 있는 영화 2편" in text_of(events)


def test_no_subscriptions_gives_five_general(client, model, web):  # R-08
    web.contexts[SESSION] = context([])
    events = run(
        client, model, web, pick(*range(1, 9)), candidates=[candidate(i) for i in range(1, 9)]
    )
    assert ids(events) == [1, 2, 3, 4, 5]
    assert {c["category"] for c in cards(events)} == {"general"}
    assert "구독 OTT를 설정하면" in text_of(events)


def test_my_ott_only_drops_other_otts(client, model, web):  # R-09
    available(web, 1, DISNEY)
    available(web, 2, NETFLIX)
    available(web, 3, DISNEY)
    pool = [candidate(i) for i in (1, 2, 3)]
    events = run(
        client,
        model,
        web,
        pick(1, 2, 3, only_my_ott=True),
        candidates=pool,
        question="내 OTT에서만 추천해줘",
    )
    assert ids(events) == [2] and cards(events)[0]["category"] == "my_ott"
    available(web, 2, DISNEY)
    events = run(
        client,
        model,
        web,
        pick(1, 2, 3, only_my_ott=True),
        candidates=pool,
        question="내 OTT에서만 추천해줘",
    )
    assert cards(events) == [] and text_of(events) == TEXT["none_my_ott"]


def test_rent_or_buy_only_is_excluded(client, model, web):  # R-10
    available(web, 1, WAVVE_RENT)
    available(web, 2, NETFLIX, WAVVE_RENT)
    events = run(client, model, web, pick(1, 2), candidates=[candidate(1), candidate(2)])
    assert ids(events) == [2]
    assert [p["code"] for p in cards(events)[0]["providers"]] == ["netflix", "wavve"]


def test_unverified_providers_are_excluded(client, model, web):  # R-11
    available(web, 1, status="unavailable")
    available(web, 2, NETFLIX)
    events = run(client, model, web, pick(1, 2), candidates=[candidate(1), candidate(2)])
    assert ids(events) == [2]
    assert "OTT 정보를 확인하지 못해 제외했어" in text_of(events)


def test_only_mapped_kr_providers_count(client, model, web):  # R-12
    # Web returns KR offers only; an offer without a catalog code is not a verified OTT.
    available(web, 1, offer(None, "Unknown Stream", subscribed=False))
    available(web, 2, offer(None, "Unknown Stream"), DISNEY)
    events = run(client, model, web, pick(1, 2), candidates=[candidate(1), candidate(2)])
    assert ids(events) == [2]
    assert [p["code"] for p in cards(events)[0]["providers"]] == ["disney_plus"]


def test_web_quality_verdict_is_final(client, model, web, on_netflix):  # R-13..R-16
    # Web's recommendable() (99/100 votes, Korean overview, poster, any-script title) decides.
    pool = [
        candidate(1, recommendable=False),
        candidate(2, title="1917"),
        candidate(3, recommendable=False, overview=None),
        candidate(4, title="Se7en"),
    ]
    events = run(client, model, web, pick(1, 2, 3, 4), candidates=pool)
    assert ids(events) == [2, 4]


def test_direct_questions_ignore_the_quality_filter(client, model, web):  # R-17
    web.lists["search"] = [candidate(7, recommendable=False, title="저예산 영화")]
    web.details[7] = facts(7, recommendable=False, title="저예산 영화")
    model.script = [
        uses(("search_movies", {"q": "저예산 영화"})),
        final({"intent": "movie_info", "movie_id": 7, "fields": ["director"]}),
    ]
    _, events = ask(client, "저예산 영화 감독 알려줘")
    assert "크리스토퍼 놀란" in text_of(events)


def test_twenty_candidates_at_most(client, model, web, on_netflix):  # R-18
    # One list call leaves 5 of the 20 slots free (R2); the 20-title cap over the request is
    # covered in test_r2_quality.py (P-07).
    events = run(
        client, model, web, pick(21, 22, 16, 1), candidates=[candidate(i) for i in range(1, 26)]
    )
    assert ids(events) == [1]
    view = model.calls[1][0][-1]["content"][0]["toolResult"]["content"][0]["json"]
    assert len(view["movies"]) == 15 and "15편까지" in view["note"] and view["has_next"] is False


def test_five_cards_at_most(client, model, web):  # R-19
    for movie_id in range(1, 5):
        available(web, movie_id, NETFLIX)
    for movie_id in range(5, 9):
        available(web, movie_id, DISNEY)
    events = run(
        client, model, web, pick(*range(1, 9)), candidates=[candidate(i) for i in range(1, 9)]
    )
    assert ids(events) == [1, 2, 3, 5, 6]
    assert [c["category"] for c in cards(events)] == ["my_ott"] * 3 + ["other_ott"] * 2
    assert web.queries("providers")[-1]["movie_id"] == 6  # stops once every group is full


def test_cards_hold_only_web_data_and_server_reasons(client, model, web, on_netflix):  # R-20
    model_says = final(
        {
            "intent": "recommend",
            "selected_movies": [
                {
                    "movie_id": 1,
                    "reason_code": "theme_match",
                    "reason": "감독이 봉준호라서",
                    "poster_url": "http://evil/p.jpg",
                    "title": "가짜 제목",
                }
            ],
        }
    )
    events = run(client, model, web, model_says, candidates=[candidate(1)])
    card = cards(events)[0]
    assert card["movie"] == candidate(1)["movie"]  # the Web DTO, untouched
    assert "봉준호" not in str(events) and "evil" not in str(events) and "가짜" not in str(events)
    assert card["reason"].startswith("SF 장르 작품으로")
    assert set(card) == {"movie", "providers", "reason", "category"}


def test_few_or_no_valid_candidates(client, model, web, on_netflix):  # R-21
    events = run(
        client, model, web, pick(1, 2), candidates=[candidate(1), candidate(2, watched=True)]
    )
    assert ids(events) == [1] and "영화 1편" in text_of(events)
    events = run(client, model, web, pick(5), candidates=[candidate(1)])
    assert cards(events) == [] and text_of(events) == TEXT["none"]
    assert [n for n, _ in events] == ["start", "delta", "done"]


def test_requested_genre_must_match(client, model, web, on_netflix):  # R-21
    pool = [candidate(1, genres=(18,)), candidate(2, genres=(878, 18))]
    events = run(client, model, web, pick(1, 2, genre_ids=[878]), candidates=pool)
    assert ids(events) == [2] and "SF 장르 작품이야." in cards(events)[0]["reason"]


def test_users_are_never_mixed(client, model, web):  # R-22
    other = "sess-other"
    web.users[other] = {"user_id": "user-b", "onboarding_completed": True}
    web.contexts[other] = context(["disney_plus"], genre_ids=(18,))
    available(web, 1, NETFLIX)
    run(client, model, web, pick(1), candidates=[candidate(1)])
    first_system = model.calls[0][1][1]["text"]
    client.cookies.set("foglio_session", other)
    model.calls.clear()
    run(client, model, web, pick(1), candidates=[candidate(1)])
    second_system = model.calls[0][1][1]["text"]
    assert "netflix" in first_system and "SF" in first_system
    assert "disney_plus" in second_system and "netflix" not in second_system
    sessions = {s for kind, s, _ in web.calls[-4:]}
    assert sessions == {other}  # every Web call of the 2nd chat carried only its cookie
