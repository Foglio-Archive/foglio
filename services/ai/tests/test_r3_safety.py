"""FGL-09-B-R3 server safety checks that do not depend on the model (stubbed here).

- a reselect turn cannot drop the first answer's conditions
- an explicit mood next to a genre ("잔잔한 액션") is kept
- a named OTT ("넷플릭스에서") is enforced on every card
- an earlier turn's OTT condition does not override "OTT 상관없이" or a new OTT
"""

import pytest

from app.services.orchestrator import MOOD_NOTE, TEXT
from tests.conftest import DISNEY, NETFLIX, ask, candidate, cards, offer, text_of
from tests.test_r2_quality import CALM, CHAOS, DISCOVER, answer, ids, mood, run

WAVVE = offer("wavve", "웨이브", subscribed=True, provider_id=356)


def on(web, movie_id, *offers):
    web.offers[movie_id] = {"movie_id": movie_id, "providers": list(offers),
                            "providers_status": "available"}  # fmt: skip


@pytest.fixture(autouse=True)
def on_netflix(web):
    for movie_id in range(1, 100):
        on(web, movie_id, NETFLIX)


def test_reselect_keeps_the_first_answers_conditions(client, model, web):
    # First answer: calm, drama, no horror. Every pick is dropped, so the model chooses again;
    # its second answer forgets the conditions and picks a horror title without evidence.
    web.lists["discover"] = [candidate(1, genres=(18,), overview=CHAOS), candidate(2, genres=(27,))]
    first = answer(mood(1, "혼자 남겨진 소년이"), moods=["calm"], genre_ids=[18],
                   excluded_genre_ids=[27])  # fmt: skip
    second = answer({"movie_id": 2, "reason_code": "genre_match"})
    model.script = [DISCOVER, first, second]
    _, events = ask(client, "공포 말고 잔잔한 드라마 추천해 줘")
    assert len(model.calls) == 3  # the reselect turn happened
    assert cards(events) == [] and text_of(events) == TEXT["none_mood"]


def test_an_explicit_mood_next_to_a_genre_is_kept(client, model, web):
    pool = [candidate(1, genres=(28,), overview=CALM), candidate(2, genres=(28,))]
    reply = answer(mood(1, "작은 서점을 지키는"), {"movie_id": 2}, moods=["calm"],
                   genre_ids=[28])  # fmt: skip
    events = run(client, model, web, reply, pool, "잔잔한 액션 영화 추천해 줘")
    assert ids(events) == [1] and MOOD_NOTE in text_of(events)  # 2 has no evidence
    assert "잔잔한 이야기" in cards(events)[0]["reason"]


def test_a_carried_mood_still_yields_to_a_new_genre(client, model, web):
    pool = [candidate(1, genres=(28,), overview=CHAOS)]
    reply = answer(mood(1, None), moods=["calm"], genre_ids=[28])
    events = run(client, model, web, reply, pool, "잔잔한 영화", "…", "이번에는 액션 영화")
    assert ids(events) == [1] and MOOD_NOTE not in text_of(events)


def test_a_named_ott_is_enforced(client, model, web):
    on(web, 1, DISNEY)
    on(web, 2, NETFLIX)
    on(web, 3, WAVVE)
    pool = [candidate(i) for i in (1, 2, 3)]
    reply = answer({"movie_id": 1}, {"movie_id": 2}, {"movie_id": 3}, provider_codes=["netflix"])
    events = run(client, model, web, reply, pool, "넷플릭스에서 볼 영화 추천해 줘")
    assert ids(events) == [2]
    assert "넷플릭스" in cards(events)[0]["reason"]
    # an unsubscribed OTT asked by name: only titles on it, as "other OTT"
    reply = answer({"movie_id": 1}, {"movie_id": 2}, {"movie_id": 3},
                   provider_codes=["disney_plus"])  # fmt: skip
    events = run(client, model, web, reply, pool, "이번에는 디즈니+ 영화")
    assert ids(events) == [1] and cards(events)[0]["category"] == "other_ott"
    reply = answer({"movie_id": 2}, provider_codes=["disney_plus"])
    events = run(client, model, web, reply, pool, "디즈니+ 영화 추천해 줘")
    assert cards(events) == [] and text_of(events) == TEXT["none_provider"]


def test_a_named_ott_needs_the_user_to_name_it(client, model, web):
    on(web, 1, DISNEY)
    pool = [candidate(1), candidate(2)]
    reply = answer({"movie_id": 1}, {"movie_id": 2}, provider_codes=["netflix", "coupang"])
    assert ids(run(client, model, web, reply, pool, "SF 영화 추천해 줘")) == [1, 2]


def test_earlier_ott_conditions_do_not_override_a_new_one(client, model, web):
    on(web, 1, DISNEY)
    pool = [candidate(1), candidate(2)]
    # "OTT 상관없이" after "내 OTT에서": a stale only_my_ott is ignored
    stale = answer({"movie_id": 1}, {"movie_id": 2}, only_my_ott=True)
    events = run(client, model, web, stale, pool, "내 OTT에서 볼 영화", "…",
                 "OTT 상관없이 추천해 줘")  # fmt: skip
    assert ids(events) == [1, 2]
    # a follow-up without OTT words keeps the earlier "내 OTT"
    events = run(client, model, web, stale, pool, "내 OTT에서 볼 영화", "…",
                 "조금 더 잔잔한 걸로")  # fmt: skip
    assert ids(events) == [2]
    # a stale named OTT is replaced by a newly named one
    stale = answer({"movie_id": 1}, {"movie_id": 2}, provider_codes=["netflix"])
    events = run(client, model, web, stale, pool, "넷플릭스에서 볼 영화", "…",
                 "이번에는 디즈니+ 영화")  # fmt: skip
    assert ids(events) == [1]


def test_a_negated_ott_is_not_enforced(client, model, web):
    on(web, 1, DISNEY)
    pool = [candidate(1), candidate(2)]
    reply = answer({"movie_id": 1}, {"movie_id": 2})
    events = run(client, model, web, reply, pool, "넷플릭스 말고 다른 데서 볼 영화")
    assert ids(events) == [1, 2]  # "넷플릭스 말고" never becomes a Netflix-only filter


def test_coupang_play_is_not_claimed(client, model, web):
    pool = [candidate(1), candidate(2)]
    reply = answer({"movie_id": 1}, {"movie_id": 2})
    events = run(client, model, web, reply, pool, "쿠팡플레이에서 볼 영화 추천해 줘")
    assert cards(events) == [] and text_of(events) == TEXT["unverified_provider"]
