"""R1-03: only Web-verified recommendable titles count toward the 20-candidate cap.

Lookups for movie questions (non-recommendable titles, details) live in a separate, bounded
store and can never become cards."""

import logging

import pytest

from app.services.orchestrator import TEXT
from app.services.tools import MAX_LOOKUPS
from tests.conftest import NETFLIX, ask, candidate, cards, facts, final, offer, text_of, uses


def pick(*ids, **extra) -> dict:
    picks = [{"movie_id": i, "reason_code": "genre_match"} for i in ids]
    return final({"intent": "recommend", "selected_movies": picks, **extra})


def ids(events) -> list[int]:
    return [c["movie"]["id"] for c in cards(events)]


def view(model, call: int, index: int = 0) -> dict:
    blocks = model.calls[call][0][-1]["content"]
    return [b["toolResult"] for b in blocks if "toolResult" in b][index]["content"][0]["json"]


@pytest.fixture(autouse=True)
def on_netflix(web):
    for movie_id in range(1, 200):
        web.offers[movie_id] = {"movie_id": movie_id, "providers": [NETFLIX],
                                "providers_status": "available"}  # fmt: skip


def test_low_quality_page_does_not_use_up_the_cap(client, model, web):
    web.lists["discover"] = {
        1: [candidate(i, recommendable=False) for i in range(1, 21)],
        2: [candidate(i) for i in range(21, 24)],
    }
    model.script = [uses(("discover_movies", {"page": 1})),
                    uses(("discover_movies", {"page": 2})), pick(21, 22, 23)]  # fmt: skip
    _, events = ask(client, "SF 추천해줘")
    first = view(model, 1)
    assert first["has_next"] is True and "상한" not in first["note"]  # page 2 is still open
    assert "다음 page" in first["note"]
    assert first["usable"] == 0
    assert ids(events) == [21, 22, 23]


def test_cap_counts_twenty_unique_recommendable_titles(client, model, web):
    web.lists["discover"] = {
        1: [candidate(i) for i in range(1, 16)] + [candidate(i, recommendable=False)
                                                   for i in range(100, 105)],
        2: [candidate(i) for i in range(10, 31)],  # 10..15 repeat page 1
    }  # fmt: skip
    model.script = [uses(("discover_movies", {"page": 1})),
                    uses(("discover_movies", {"page": 2})), pick(20, 26, 1)]  # fmt: skip
    _, events = ask(client, "추천해줘")
    second = view(model, 2)
    shown = [m["movie_id"] for m in second["movies"]]  # discover shows recommendable rows only
    assert shown == list(range(10, 21))  # 15 from page 1 + 16..20 new = 20 unique
    assert second["has_next"] is False and "상한" in second["note"]
    assert ids(events) == [20, 1]  # 26 is past the cap: neither shown nor usable


def test_watched_titles_do_not_use_up_the_cap(client, model, web):
    web.lists["discover"] = {
        1: [candidate(i, watched=True) for i in range(1, 21)],
        2: [candidate(i) for i in range(21, 24)],
    }
    model.script = [uses(("discover_movies", {"page": 1})),
                    uses(("discover_movies", {"page": 2})), pick(1, 21, 22)]  # fmt: skip
    _, events = ask(client, "안 본 영화 추천해줘")
    assert view(model, 1)["has_next"] is True and view(model, 1)["usable"] == 0
    assert ids(events) == [21, 22]  # watched 1 is left out by default


def test_watched_titles_when_the_user_allows_them(client, model, web):
    web.lists["discover"] = [candidate(1, watched=True), candidate(2)]
    model.script = [uses(("discover_movies", {})), pick(1, 2, include_watched=True)]
    _, events = ask(client, "봤던 영화도 괜찮아")
    assert ids(events) == [1, 2]


def test_movie_questions_skip_the_quality_filter_even_after_the_cap(client, model, web):
    web.lists["discover"] = [candidate(i) for i in range(1, 21)]
    web.lists["search"] = [candidate(150, recommendable=False, overview=None, title="미번역 영화")]
    web.details[150] = facts(150, recommendable=False, title="미번역 영화")
    question = final({"intent": "movie_info", "movie_id": 150, "fields": ["director"]})
    model.script = [uses(("discover_movies", {})), uses(("search_movies", {"q": "미번역"})),
                    question]  # fmt: skip
    _, events = ask(client, "미번역 영화 감독은?")
    assert "「미번역 영화」" in text_of(events) and "크리스토퍼 놀란" in text_of(events)
    assert view(model, 2)["movies"][0]["movie_id"] == 150  # shown although the cap is full


def test_details_cannot_bypass_the_cap(client, model, web):
    web.lists["discover"] = {1: [candidate(i) for i in range(1, 11)],
                             2: [candidate(i) for i in range(11, 21)]}  # fmt: skip
    web.details[99] = facts(99)  # recommendable, but looked up after the cap was full
    model.script = [uses(("discover_movies", {"page": 1})), uses(("discover_movies", {"page": 2})),
                    uses(("get_movie_details", {"movie_id": 99})), pick(99, 1)]  # fmt: skip
    _, events = ask(client, "추천해줘")
    assert ids(events) == [1]


def test_details_of_low_quality_titles_never_become_cards(client, model, web):
    web.details[7] = facts(7, recommendable=False)
    model.script = [uses(("get_movie_details", {"movie_id": 7})), pick(7)]
    _, events = ask(client, "추천해줘")
    assert cards(events) == [] and text_of(events).startswith(TEXT["none"])


def test_details_with_room_join_the_candidates(client, model, web):
    web.details[8] = facts(8)
    model.script = [uses(("get_movie_details", {"movie_id": 8})), pick(8)]
    _, events = ask(client, "8번 영화 추천해줘")
    assert ids(events) == [8]


def test_lookup_store_is_bounded(client, model, web):
    web.lists["search"] = {p: [candidate(p * 100 + i, recommendable=False) for i in range(20)]
                           for p in range(1, 6)}  # fmt: skip
    model.script = [uses(*[("search_movies", {"q": "x", "page": p}) for p in range(1, 6)]),
                    final({"intent": "movie_info", "movie_id": 519})]  # fmt: skip
    _, events = ask(client, "영화 찾아줘")
    shown = sum(len(r["toolResult"]["content"][0]["json"].get("movies", []))
                for r in model.calls[1][0][-1]["content"] if "toolResult" in r)  # fmt: skip
    assert shown == MAX_LOOKUPS < 100
    assert text_of(events) == TEXT["not_found"]  # 519 was past the bound: never verified


def test_paging_stays_inside_the_tool_budget(client, model, web):
    web.lists["discover"] = {p: [candidate(p * 100 + i, recommendable=False) for i in range(20)]
                             for p in range(1, 6)}  # fmt: skip
    model.script = [uses(("discover_movies", {"page": p})) for p in range(1, 7)]
    ask(client, "추천해줘")
    assert len(web.queries("discover")) == 5 and len(model.calls) == 6


def test_server_checks_are_logged_apart_from_model_tools(client, model, web, caplog):
    caplog.set_level(logging.INFO, logger="app.kino")
    web.lists["discover"] = [candidate(1), candidate(2)]
    model.script = [uses(("discover_movies", {})), pick(1, 2)]
    ask(client, "추천해줘")
    line = next(r.getMessage() for r in caplog.records if r.name == "app.kino")
    assert "tool_calls=1 " in line and "verify_calls=2 " in line and "candidates=2 " in line


def test_a_full_watched_store_does_not_stop_paging(client, model, web):
    web.lists["discover"] = {1: [candidate(i, watched=True) for i in range(1, 21)],
                             2: [candidate(i, watched=True) for i in range(21, 41)],
                             3: [candidate(41)]}  # fmt: skip
    model.script = [uses(("discover_movies", {"page": p})) for p in (1, 2, 3)] + [pick(41)]
    _, events = ask(client, "추천해줘")
    assert view(model, 2)["has_next"] is True and "상한" not in view(model, 2).get("note", "")
    assert ids(events) == [41]


def test_person_tool_finds_an_actors_movies(client, model, web):  # FGL-16-B
    web.lists["person"] = [candidate(1), candidate(2, recommendable=False), candidate(3)]
    model.script = [uses(("search_person_movies", {"name": "톰 크루즈", "role": "actor"})),
                    pick(1, 3)]  # fmt: skip
    _, events = ask(client, "톰 크루즈 영화 추천해줘")
    sent = web.queries("person")[0]
    assert sent == {"action": "person", "name": "톰 크루즈", "role": "actor",
                    "sort": "popular", "page": 1}  # fmt: skip
    shown = view(model, 1)
    assert shown["person"] == "톰 크루즈"
    assert [m["movie_id"] for m in shown["movies"]] == [1, 3]  # only recommendable rows
    assert ids(events) == [1, 3]


def test_person_tool_reports_an_unknown_name(client, model, web):  # FGL-16-B
    web.person = None
    model.script = [uses(("search_person_movies", {"name": "없는사람"})),
                    final({"intent": "recommend", "selected_movies": []})]  # fmt: skip
    ask(client, "없는사람 영화")
    shown = view(model, 1)
    assert shown["person"] is None and "찾지 못했다" in shown["note"]


def test_person_tool_rejects_bad_input(client, model, web):  # FGL-16-B
    model.script = [uses(("search_person_movies", {"name": "x", "role": "writer"})),
                    final({"intent": "recommend", "selected_movies": []})]  # fmt: skip
    ask(client, "x")
    assert view(model, 1)["fields"] == ["role"] and web.queries("person") == []


def test_person_titles_without_a_kr_subscription_still_show(client, model, web):  # local fix
    web.lists["person"] = [candidate(1), candidate(2)]
    web.offers[1] = {"movie_id": 1, "providers_status": "available",
                     "providers": [offer("wavve", "웨이브", types=("rent", "buy"))]}  # fmt: skip
    web.offers[2] = {"movie_id": 2, "providers": [], "providers_status": "empty"}
    model.script = [uses(("search_person_movies", {"name": "호날두"})), pick(1, 2)]
    _, events = ask(client, "호날두 나온 영화 알려줘")
    shown = cards(events)
    assert [c["movie"]["id"] for c in shown] == [1, 2]
    assert {c["category"] for c in shown} == {"elsewhere"}
    assert "웨이브에서 대여·구매할 수 있어" in shown[0]["reason"]
    assert "국내 OTT에서는 아직 볼 수 없는 작품" in shown[1]["reason"]
    assert "국내 OTT에서 구독으로 볼 수 없어" in text_of(events)


def test_other_lists_without_a_kr_subscription_stay_empty(client, model, web):  # local fix
    web.lists["discover"] = [candidate(1)]
    web.offers[1] = {"movie_id": 1, "providers": [], "providers_status": "empty"}
    model.script = [uses(("discover_movies", {"page": 1})), pick(1), pick(1)]
    _, events = ask(client, "SF 추천해줘")
    assert cards(events) == []


def test_person_films_are_not_answered_as_one_same_named_title(client, model, web):  # local fix
    web.lists["person"] = [candidate(1), candidate(2)]
    model.script = [uses(("search_person_movies", {"name": "리오넬 메시"})),
                    final({"intent": "movie_info", "movie_id": 1}),  # the 2014 「메시」 reading
                    pick(1, 2)]  # fmt: skip
    _, events = ask(client, "메시 나온 영화 알려줘")
    assert ids(events) == [1, 2]
    assert "인물이 나온 영화 목록" in model.calls[2][0][-1]["content"][0]["text"]


def test_a_title_question_after_no_person_search_stays_movie_info(client, model, web):
    web.lists["search"] = [candidate(1)]
    web.details[1] = facts(1)
    model.script = [
        uses(("search_movies", {"q": "메시"})),
        final({"intent": "movie_info", "movie_id": 1}),
    ]
    _, events = ask(client, "메시 줄거리 알려줘")
    assert cards(events) == [] and len(model.calls) == 2


def test_context_names_favorite_and_frequent_artists():  # local fix
    from app.services.orchestrator import context_prompt

    ctx = {
        "preferences": {"genre_ids": [], "provider_codes": []},
        "watched_movie_ids": [],
        "favorite_artists": [{"name": "A", "roles": ["director"]}],
        "report": {"top_artists": [{"name": "B", "roles": ["actor"], "watched_count": 3}]},
    }
    text = context_prompt(ctx)
    assert "좋아하는 아티스트(직접 등록): A(감독)" in text
    assert "자주 본 아티스트(관람 기록): B(배우) 3편" in text
    empty = context_prompt({**ctx, "favorite_artists": [], "report": {}})
    assert "직접 등록): 없음" in empty and "관람 기록): 없음" in empty
