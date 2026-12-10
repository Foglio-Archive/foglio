"""FGL-10-B: GET /internal/quiz/facts (Game only). Every fact is checked against the TMDB data
the fake serves; selection is random, so each check runs over several calls."""

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import settings
from app.main import app
from app.services import quiz_facts as qf
from tests.conftest import tmdb_movie, tmdb_page

GAME = {"X-Foglio-Game-Token": "game-secret"}
AI = {"X-Foglio-AI-Token": "ai-secret"}
PATH = "/internal/quiz/facts"
NAMES = {28: "액션", 12: "모험", 27: "공포", 35: "코미디", 878: "SF", 18: "드라마",
         53: "스릴러", 9648: "미스터리"}  # fmt: skip

# id: (title, release_date, genre_ids, directors, cast)
FILMS = {
    1: ("인터스텔라", "2014-11-05", [878, 18], [(525, "크리스토퍼 놀란")],
        [(10, "매튜 맥커너히"), (11, "앤 해서웨이"), (12, "제시카 차스테인")]),
    2: ("듄", "2021-10-20", [878, 12], [(137, "드니 빌뇌브")],
        [(20, "티모시 샬라메"), (21, "젠데이아"), (22, "레베카 퍼거슨")]),
    3: ("에이리언", "1979-05-25", [27, 878], [(578, "리들리 스콧")],
        [(30, "시고니 위버"), (31, "톰 스케릿"), (32, "존 허트")]),
    4: ("매트릭스", "1999-03-30", [28, 878], [(9339, "라나 워쇼스키"), (9340, "릴리 워쇼스키")],
        [(40, "키아누 리브스"), (41, "로런스 피시번"), (42, "캐리앤 모스")]),
    5: ("블레이드 러너 2049", "2017-10-04", [878, 9648], [(137, "드니 빌뇌브")],
        [(50, "라이언 고슬링"), (51, "해리슨 포드"), (52, "아나 데 아르마스")]),
    6: ("그래비티", "2013-10-03", [878, 53], [(11218, "알폰소 쿠아론")],
        [(60, "샌드라 블록"), (61, "조지 클루니"), (10, "매튜 맥커너히")]),
    7: ("고질라", "2014-05-14", [28, 878], [(99, "가렛 에드워즈")],
        [(70, "애런 존슨"), (71, "애런 존슨"), (72, "켄 와타나베")]),  # namesakes
    8: ("2019년의 여름", "2019-06-01", [18, 35], [(88, "김감독")],
        [(80, "배우 팔"), (81, "배우 팔일"), (82, "배우 팔이")]),  # year in the title
}  # fmt: skip
LOW = [tmdb_movie(90, vote_count=99), tmdb_movie(91, overview="English only."),
       tmdb_movie(92, adult=True), tmdb_movie(93, poster_path=None)]  # fmt: skip


@pytest.fixture(autouse=True)
def tokens(monkeypatch):
    monkeypatch.setattr(settings, "ai_web_internal_token", SecretStr("ai-secret"))
    monkeypatch.setattr(settings, "game_web_internal_token", SecretStr("game-secret"))


def details(movie_id: int) -> dict:
    title, date, genres, directors, cast = FILMS[movie_id]
    return tmdb_movie(movie_id, title=title, release_date=date, genre_ids=genres) | {
        "genres": [{"id": g, "name": NAMES[g]} for g in genres],
        "credits": {
            "crew": [{"id": p, "name": n, "job": "Director"} for p, n in directors]
            + [{"id": 5000 + movie_id, "name": "작곡가", "job": "Original Music Composer"}],
            "cast": [{"id": p, "name": n, "order": i} for i, (p, n) in enumerate(cast)],
        },
    }


@pytest.fixture
def films(fake_tmdb):
    listed = [tmdb_movie(i, title=FILMS[i][0], release_date=FILMS[i][1], genre_ids=FILMS[i][2])
              for i in FILMS]  # fmt: skip
    fake_tmdb.route("/discover/movie", tmdb_page(listed + LOW))
    for movie_id in FILMS:
        fake_tmdb.route(f"/movie/{movie_id}", details(movie_id))
    for low in LOW:  # complete details: only the quality check keeps them out
        fake_tmdb.route(f"/movie/{low['id']}", low | {
            "genres": [{"id": 878, "name": "SF"}, {"id": 18, "name": "드라마"}],
            "credits": {"crew": [{"id": 7000 + low["id"], "name": f"감독{low['id']}",
                                  "job": "Director"}],
                        "cast": [{"id": 7100 + low["id"] * 10 + i, "name": f"배우{low['id']}-{i}",
                                  "order": i} for i in range(3)]},
        })  # fmt: skip
    return fake_tmdb


def get(params=None, headers=GAME):
    return TestClient(app).get(PATH, params=params or {"mode": "all", "count": 5}, headers=headers)


def answer(fact) -> str:
    return next(
        c["text"] for c in fact["candidates"] if c["candidate_id"] == fact["correct_candidate_id"]
    )  # noqa: E501


def wrong(fact) -> list[str]:
    return [
        c["text"] for c in fact["candidates"] if c["candidate_id"] != fact["correct_candidate_id"]
    ]  # noqa: E501


def check_fact(fact: dict) -> None:
    """The single-correct-answer rules of 06 §9, against the fake TMDB data."""
    title, date, genres, directors, cast = FILMS[fact["movie_id"]]
    texts = [c["text"] for c in fact["candidates"]]
    assert len(texts) == 4 == len({t.casefold() for t in texts})
    assert len({c["candidate_id"] for c in fact["candidates"]}) == 4
    assert fact["movie_title"] == title and fact["genre_ids"] == genres
    question = fact["title_clue"] if fact["category"] == "title" else title
    assert not any(t.casefold() in question.casefold() for t in texts)  # Game's leak check
    cast_names = {n for _, n in cast}
    category, right = fact["category"], answer(fact)
    if category == "director":
        assert len(directors) == 1 and right == directors[0][1]
        assert not {n for _, n in directors} & set(wrong(fact))
    elif category == "actor":
        assert right in {n for _, n in cast[:3]} and not cast_names & set(wrong(fact))
        assert [n for _, n in cast].count(right) == 1  # no namesake as the answer
    elif category == "release_year":
        assert right == f"{date[:4]}년" and fact["explanation"].endswith(f"{date}입니다.")
    elif category == "genre":
        assert right in {NAMES[g] for g in genres}
        assert not {NAMES[g] for g in genres} & set(wrong(fact))
    else:  # title: only the answer was directed by the clue's director
        assert len(directors) == 1 and right == title
        assert fact["title_clue"] == f"{directors[0][1]} 감독이 연출한 {date[:4]}년 개봉 영화"
        by_title = {t: d for t, _, _, d, _ in FILMS.values()}
        for other in wrong(fact):
            assert directors[0][0] not in {p for p, _ in by_title[other]}
    assert fact["title_clue"] is None or category == "title"


def test_game_token_only(films):
    assert get(headers={}).status_code == 403
    assert get(headers=AI).json()["error"]["code"] == "INTERNAL_FORBIDDEN"
    assert get(headers={"X-Foglio-Game-Token": "wrong"}).status_code == 403
    res = get()  # no user cookie needed
    assert res.status_code == 200 and res.headers["Cache-Control"] == "no-store"


def test_unset_game_secret_refuses_everyone(films, monkeypatch):
    monkeypatch.setattr(settings, "game_web_internal_token", SecretStr(""))
    assert get(headers={"X-Foglio-Game-Token": ""}).status_code == 403


def test_all_mode_facts_are_verified(films):
    for _ in range(8):
        res = get()
        assert res.status_code == 200
        facts = res.json()["facts"]
        assert 5 <= len(facts) <= 10
        assert len({f["fact_id"] for f in facts}) == len(facts)
        assert len({(f["movie_id"], f["category"]) for f in facts}) == len(facts)
        assert {f["category"] for f in facts} == set(qf.CATEGORIES)
        for fact in facts:
            assert fact["movie_id"] in FILMS  # never a low-quality or adult title
            check_fact(fact)


def test_ambiguous_facts_are_never_asked(films):
    seen = []
    for _ in range(10):
        seen += get().json()["facts"]
    pairs = {(f["movie_id"], f["category"]) for f in seen}
    assert (4, "director") not in pairs and (4, "title") not in pairs  # co-directed
    assert (8, "release_year") not in pairs  # "2019년" would be in the question
    titles = [f for f in seen if f["category"] == "title" and f["movie_id"] in (2, 5)]
    for fact in titles:  # 듄 and 블레이드 러너 2049 share a director: never options together
        assert {"듄", "블레이드 러너 2049"} - {c["text"] for c in fact["candidates"]}
    for fact in [f for f in seen if f["category"] == "actor"]:
        assert answer(fact) != "애런 존슨"
        if fact["movie_id"] in (1, 6):
            assert "매튜 맥커너히" not in wrong(fact)  # in both casts: never a wrong answer


def test_genre_mode(films):
    for _ in range(5):
        res = get({"mode": "genre", "genre_id": 878, "count": 5})
        assert res.status_code == 200
        for fact in res.json()["facts"]:
            assert 878 in fact["genre_ids"] and fact["movie_id"] != 8
            check_fact(fact)
    params = films.params("/discover/movie")[-1]
    assert params["with_genres"] == "878" and params["vote_count.gte"] == "100"
    assert params["include_adult"] == "false"


@pytest.mark.parametrize(
    "params,status,field",
    [({"mode": "genre", "count": 5}, 400, "genre_id"),
     ({"mode": "all", "genre_id": 878, "count": 5}, 400, "genre_id"),
     ({"mode": "genre", "genre_id": 99999, "count": 5}, 400, "genre_id"),
     ({"mode": "random", "count": 5}, 422, "mode"),
     ({"mode": "all", "count": 0}, 422, "count"),
     ({"mode": "all", "count": 11}, 422, "count")],
)  # fmt: skip
def test_bad_queries(films, params, status, field):
    res = get(params)
    assert res.status_code == status and field in res.json()["error"]["fields"]


def test_too_few_verified_facts(fake_tmdb):
    fake_tmdb.route("/discover/movie", tmdb_page([tmdb_movie(1, title="인터스텔라")]))
    fake_tmdb.route("/movie/1", details(1))
    res = get()
    assert (res.status_code, res.json()["error"]["code"]) == (409, "QUIZ_FACTS_INSUFFICIENT")


def test_tmdb_outage_is_not_a_lack_of_facts(films):
    films.route("/discover/movie", (503, {}))
    assert get().json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    films.route("/discover/movie", tmdb_page([tmdb_movie(i) for i in FILMS]))
    for movie_id in FILMS:
        films.route(f"/movie/{movie_id}", (503, {}))
    res = get()
    assert res.status_code == 503 and res.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"


def test_lookups_are_bounded_and_cached(films):
    assert get().status_code == 200
    details_calls = sum(films.count(f"/movie/{i}") for i in FILMS)
    assert films.count("/discover/movie") == 1 and details_calls <= qf.DETAIL_LIMIT
    assert get().status_code == 200  # same pool: served from the cache
    assert films.count("/discover/movie") == 1
    assert sum(films.count(f"/movie/{i}") for i in FILMS) == details_calls


def test_second_page_is_drawn_when_there_is_one(fake_tmdb):
    page1 = tmdb_page([tmdb_movie(i, title=FILMS[i][0], genre_ids=FILMS[i][2]) for i in FILMS],
                      total_results=200)  # fmt: skip
    fake_tmdb.route("/discover/movie", page1)
    for movie_id in FILMS:
        fake_tmdb.route(f"/movie/{movie_id}", details(movie_id))
    assert get().status_code == 200
    pages = sorted(int(p["page"]) for p in fake_tmdb.params("/discover/movie"))
    assert pages[0] == 1 and len(pages) == 2 and 2 <= pages[1] <= qf.POOL_PAGES


NBSP_NAME = "개릿 헤들런드"  # TMDB text may hold a no-break space


def test_options_are_readable_and_normalized(films):
    # 9: a director in another script and a title with a symbol; 10: a no-break space name.
    FILMS[9] = ("썬더볼츠*", "2025-04-30", [28, 878], [(900, "Վաչե Թովմասյան")],
                [(901, "플로렌스 퓨"), (902, "세바스찬 스탠"), (903, "데이비드 하버")])  # fmt: skip
    FILMS[10] = ("트론", "2010-12-10", [28, 878], [(910, "조셉 코신스키")],
                 [(911, NBSP_NAME), (912, "제프 브리지스"), (913, "올리비아 와일드")])  # fmt: skip
    try:
        listed = [tmdb_movie(i, title=FILMS[i][0], release_date=FILMS[i][1],
                             genre_ids=FILMS[i][2]) for i in FILMS]  # fmt: skip
        films.route("/discover/movie", tmdb_page(listed))
        for movie_id in (9, 10):
            films.route(f"/movie/{movie_id}", details(movie_id))
        seen = []
        for _ in range(10):
            seen += get().json()["facts"]
        texts = {c["text"] for f in seen for c in f["candidates"]}
        assert "Վաչե Թովմասյան" not in texts and "썬더볼츠*" not in texts
        assert 9 not in {f["movie_id"] for f in seen}  # its title itself is not readable
        assert NBSP_NAME not in texts
        for fact in seen:
            texts = [c["text"] for c in fact["candidates"]]
            assert all(" ".join(t.split()) == t for t in texts)
    finally:
        FILMS.pop(9)
        FILMS.pop(10)


def test_unreadable_people_still_count_for_ambiguity(films):
    # Real case: 헥스: 마녀왕국 has two directors, one with a Thai name. The unreadable one
    # is never an option, but the film is still co-directed and its cast still counts.
    FILMS[11] = ("헥스", "2025-11-26", [28, 878], [(1100, "제이슨 핸드"), (1101, "ฝน วีระสุนทร")],
                 [(1110, "배우 하나"), (1111, "นักแสดง"), (1112, "배우 셋")])  # fmt: skip
    FILMS[12] = ("마녀", "2018-06-27", [28, 878], [(1200, "박훈정")],
                 [(1201, "김다미"), (1111, "นักแสดง"), (1202, "조민수")])  # fmt: skip
    try:
        listed = [tmdb_movie(i, title=FILMS[i][0], release_date=FILMS[i][1],
                             genre_ids=FILMS[i][2]) for i in FILMS]  # fmt: skip
        films.route("/discover/movie", tmdb_page(listed))
        for movie_id in (11, 12):
            films.route(f"/movie/{movie_id}", details(movie_id))
        seen = []
        for _ in range(12):
            seen += get().json()["facts"]
        pairs = {(f["movie_id"], f["category"]) for f in seen}
        assert (11, "director") not in pairs and (11, "title") not in pairs
        texts = {c["text"] for f in seen for c in f["candidates"]}
        assert not texts & {"ฝน วีระสุนทร", "นักแสดง"}  # never an option, right or wrong
        for fact in seen:
            check_fact(fact)
            if fact["category"] == "actor" and fact["movie_id"] == 12:
                assert answer(fact) != "นักแสดง"
    finally:
        FILMS.pop(11)
        FILMS.pop(12)
