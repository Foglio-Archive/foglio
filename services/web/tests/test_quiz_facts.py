"""FGL-10-B (+R1): GET /internal/quiz/facts (Game only). Every fact is checked against the
synthetic TMDB data the fake serves (discover list, details + credits, title search);
selection is random, so each check runs over several calls."""

import random
from dataclasses import dataclass, field

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import settings
from app.main import app
from app.services import quiz_facts as qf
from tests.conftest import tmdb_movie, tmdb_page
from tests.test_home import mapping  # noqa: F401  (fixture)

GAME = {"X-Foglio-Game-Token": "game-secret"}
AI = {"X-Foglio-AI-Token": "ai-secret"}
PATH = "/internal/quiz/facts"
NAMES = {
    28: "액션",
    12: "모험",
    27: "공포",
    35: "코미디",
    878: "SF",
    18: "드라마",
    53: "스릴러",
    9648: "미스터리",
}
FACT_KEYS = {
    "fact_id",
    "movie_id",
    "movie_title",
    "release_year",
    "title_clue",
    "credit_clue",
    "genre_ids",
    "category",
    "correct_candidate_id",
    "candidates",
    "explanation",
}


@dataclass
class Spec:
    """One synthetic film. People are (id, name) or raw TMDB rows (dict) for odd cases."""

    title: str
    date: str
    genres: list[int]
    directors: list
    cast: list
    detail: dict = field(default_factory=dict)  # detail-only overrides (list stays as is)
    crew: list = field(default_factory=list)  # extra raw crew rows

    def rows(self, people, job=None):
        out = []
        for i, p in enumerate(people):
            row = dict(p) if isinstance(p, dict) else {"id": p[0], "name": p[1]}
            if job:
                row["job"] = job
            else:
                row.setdefault("order", i)
            out.append(row)
        return out


BASE = {
    1: Spec(
        "인터스텔라",
        "2014-11-05",
        [878, 18],
        [(525, "크리스토퍼 놀란")],
        [(10, "매튜 맥커너히"), (11, "앤 해서웨이"), (12, "제시카 차스테인")],
    ),
    2: Spec(
        "듄",
        "2021-10-20",
        [878, 12],
        [(137, "드니 빌뇌브")],
        [(20, "티모시 샬라메"), (21, "젠데이아"), (22, "레베카 퍼거슨")],
    ),
    3: Spec(
        "에이리언",
        "1979-05-25",
        [27, 878],
        [(578, "리들리 스콧")],
        [(30, "시고니 위버"), (31, "톰 스케릿"), (32, "존 허트")],
    ),
    4: Spec(
        "매트릭스",
        "1999-03-30",
        [28, 878],
        [(9339, "라나 워쇼스키"), (9340, "릴리 워쇼스키")],
        [(40, "키아누 리브스"), (41, "로런스 피시번"), (42, "캐리앤 모스")],
    ),
    5: Spec(
        "블레이드 러너 2049",
        "2017-10-04",
        [878, 9648],
        [(137, "드니 빌뇌브")],
        [(50, "라이언 고슬링"), (51, "해리슨 포드"), (52, "아나 데 아르마스")],
    ),
    6: Spec(
        "그래비티",
        "2013-10-03",
        [878, 53],
        [(11218, "알폰소 쿠아론")],
        [(60, "샌드라 블록"), (61, "조지 클루니"), (10, "매튜 맥커너히")],
    ),
    7: Spec(
        "고질라",
        "2014-05-14",
        [28, 878],
        [(99, "가렛 에드워즈")],
        [(70, "애런 존슨"), (71, "애런 존슨"), (72, "켄 와타나베")],
    ),  # namesakes
    8: Spec(
        "2019년의 여름",
        "2019-06-01",
        [18, 35],
        [(88, "김감독")],
        [(80, "배우 팔"), (81, "배우 팔일"), (82, "배우 팔이")],
    ),  # year in the title
}
LOW = [
    tmdb_movie(90, vote_count=99),
    tmdb_movie(91, overview="English only."),
    tmdb_movie(92, adult=True),
    tmdb_movie(93, poster_path=None),
]


@pytest.fixture(autouse=True)
def tokens(monkeypatch):
    monkeypatch.setattr(settings, "ai_web_internal_token", SecretStr("ai-secret"))
    monkeypatch.setattr(settings, "game_web_internal_token", SecretStr("game-secret"))


def listed(movie_id: int, spec: Spec) -> dict:
    return tmdb_movie(movie_id, title=spec.title, release_date=spec.date, genre_ids=spec.genres)


def details(movie_id: int, spec: Spec) -> dict:
    """A TMDB detail: genres as objects (no genre_ids), credits appended."""
    raw = {k: v for k, v in listed(movie_id, spec).items() if k != "genre_ids"}
    raw |= {
        "genres": [{"id": g, "name": NAMES.get(g, str(g))} for g in spec.genres],
        "credits": {
            "crew": spec.rows(spec.directors, "Director")
            + spec.crew
            + [{"id": 5000 + movie_id, "name": "작곡가", "job": "Original Music Composer"}],
            "cast": spec.rows(spec.cast),
        },
    }
    return raw | spec.detail


class Catalog:
    """Routes the fake TMDB from Spec dicts: listed films (discover), twins (search only)."""

    def __init__(self, fake, films: dict[int, Spec], twins: dict[int, Spec] | None = None):
        self.fake, self.films, self.twins = fake, films, twins or {}
        self.install()

    def install(self):
        everyone = {**self.films, **self.twins}
        self.fake.route(
            "/discover/movie", tmdb_page([listed(i, s) for i, s in self.films.items()] + LOW)
        )
        for movie_id, spec in everyone.items():
            self.fake.route(f"/movie/{movie_id}", details(movie_id, spec))
        for low in LOW:  # complete details: only the quality check keeps them out
            spec = Spec(
                low["title"],
                low["release_date"],
                [878, 18],
                [(7000 + low["id"], "감독")],
                [(7100 + low["id"] * 10 + i, f"배우{low['id']}-{i}") for i in range(3)],
            )
            self.fake.route(f"/movie/{low['id']}", low | details(low["id"], spec) | low)

        def search(params):
            found = [listed(i, s) for i, s in everyone.items() if s.title == params["query"]]
            return tmdb_page(found)

        self.fake.route("/search/movie", search)


@pytest.fixture
def films(fake_tmdb):
    return Catalog(fake_tmdb, dict(BASE))


def get(params=None, headers=GAME):
    return TestClient(app).get(PATH, params=params or {"mode": "all", "count": 5}, headers=headers)


def collect(n=10, params=None) -> list[dict]:
    seen = []
    for _ in range(n):
        res = get(params)
        assert res.status_code == 200, res.text
        seen += res.json()["facts"]
    return seen


def answer(fact) -> str:
    return next(
        c["text"] for c in fact["candidates"] if c["candidate_id"] == fact["correct_candidate_id"]
    )


def wrong(fact) -> list[str]:
    return [
        c["text"] for c in fact["candidates"] if c["candidate_id"] != fact["correct_candidate_id"]
    ]


def names_of(people) -> set[str]:
    return {p["name"] if isinstance(p, dict) else p[1] for p in people} - {None}


def ids_of(people) -> set[int]:
    return {p["id"] if isinstance(p, dict) else p[0] for p in people}


def check_fact(fact: dict, catalog: dict[int, Spec]) -> None:
    """The single-correct-answer and identity rules of 06 §9 (+R1), against the fake data."""
    spec = catalog[fact["movie_id"]]
    assert set(fact) == FACT_KEYS
    texts = [c["text"] for c in fact["candidates"]]
    assert len(texts) == 4 == len({t.casefold() for t in texts})
    assert len({c["candidate_id"] for c in fact["candidates"]}) == 4
    assert fact["movie_title"] == spec.title and fact["genre_ids"] == spec.genres
    assert fact["release_year"] == int(spec.date[:4])  # names the film in Game's question
    # What Game's question shows: the clue alone (title), else the title (+ credit clue).
    shown = (
        [fact["title_clue"]]
        if fact["category"] == "title"
        else [fact["movie_title"], fact["credit_clue"]]
    )
    assert not any(t.casefold() in (q or "").casefold() for t in texts for q in shown)
    category, right = fact["category"], answer(fact)
    if category == "director":
        assert len(ids_of(spec.directors)) == 1 and right in names_of(spec.directors)
        assert not names_of(spec.directors) & set(wrong(fact))
    elif category == "actor":
        assert right in names_of(spec.cast[:3])
        assert not names_of(spec.cast) & set(wrong(fact))
        assert [n for n in (p[1] for p in spec.cast if isinstance(p, tuple))].count(right) <= 1
    elif category == "release_year":
        assert right == f"{spec.date[:4]}년" and fact["explanation"].endswith(f"{spec.date}입니다.")
        clue = fact["credit_clue"]  # a person really credited in that role
        if clue.endswith(" 감독 연출"):
            assert [clue.removesuffix(" 감독 연출")] == list(names_of(spec.directors))
        else:
            assert clue.endswith(" 출연") and clue.removesuffix(" 출연") in names_of(spec.cast[:3])
    elif category == "genre":
        assert right in {NAMES[g] for g in spec.genres}
        assert not {NAMES[g] for g in spec.genres} & set(wrong(fact))
    else:  # title: only the answer was directed by the clue's director
        (director,) = names_of(spec.directors)
        assert right == spec.title
        assert fact["title_clue"] == f"{director} 감독이 연출한 {spec.date[:4]}년 개봉 영화"
        by_title = {s.title: ids_of(s.directors) for s in catalog.values()}
        for other in wrong(fact):
            assert not ids_of(spec.directors) & by_title[other]
    assert fact["title_clue"] is None or category == "title"
    assert fact["credit_clue"] is None or category == "release_year"


def pairs(facts) -> set[tuple[int, str]]:
    return {(f["movie_id"], f["category"]) for f in facts}


# --- service auth and basic contract -------------------------------------------------------


def test_game_token_only(films):
    assert get(headers={}).status_code == 403
    assert get(headers=AI).json()["error"]["code"] == "INTERNAL_FORBIDDEN"
    assert get(headers={"X-Foglio-Game-Token": "wrong"}).status_code == 403
    res = get()  # no user cookie needed
    assert res.status_code == 200 and res.headers["Cache-Control"] == "no-store"


def test_unset_game_secret_refuses_everyone(films, monkeypatch):
    monkeypatch.setattr(settings, "game_web_internal_token", SecretStr(""))
    assert get(headers={"X-Foglio-Game-Token": ""}).status_code == 403


def test_all_mode_facts_are_verified(films):  # D-01, T-01..T-05, T-09, T-11
    for _ in range(8):
        facts = get().json()["facts"]
        assert 5 <= len(facts) <= 10
        assert len({f["fact_id"] for f in facts}) == len(facts)
        assert len(pairs(facts)) == len(facts)
        assert {f["category"] for f in facts} == set(qf.CATEGORIES)
        for fact in facts:
            assert fact["movie_id"] in BASE  # never a low-quality or adult title
            check_fact(fact, BASE)


def test_ambiguous_facts_are_never_asked(films):  # D-02, A-04, T-09
    seen = collect()
    assert (4, "director") not in pairs(seen) and (4, "title") not in pairs(seen)  # co-directed
    assert (8, "release_year") not in pairs(seen)  # "2019년" would be in the question
    titles = [f for f in seen if f["category"] == "title" and f["movie_id"] in (2, 5)]
    for fact in titles:  # 듄 and 블레이드 러너 2049 share a director: never options together
        assert {"듄", "블레이드 러너 2049"} - {c["text"] for c in fact["candidates"]}
    for fact in [f for f in seen if f["category"] == "actor"]:
        assert answer(fact) != "애런 존슨"
        if fact["movie_id"] in (1, 6):
            assert "매튜 맥커너히" not in wrong(fact)  # in both casts: never a wrong answer


def test_genre_mode(films):
    for fact in collect(5, {"mode": "genre", "genre_id": 878, "count": 5}):
        assert 878 in fact["genre_ids"] and fact["movie_id"] != 8
        check_fact(fact, BASE)
    params = films.fake.params("/discover/movie")[-1]
    assert params["with_genres"] == "878" and params["vote_count.gte"] == "100"
    assert params["include_adult"] == "false"


@pytest.mark.parametrize(
    "params,status,field",
    [
        ({"mode": "genre", "count": 5}, 400, "genre_id"),
        ({"mode": "all", "genre_id": 878, "count": 5}, 400, "genre_id"),
        ({"mode": "genre", "genre_id": 99999, "count": 5}, 400, "genre_id"),
        ({"mode": "random", "count": 5}, 422, "mode"),
        ({"mode": "all", "count": 0}, 422, "count"),
        ({"mode": "all", "count": 11}, 422, "count"),
    ],
)
def test_bad_queries(films, params, status, field):
    res = get(params)
    assert res.status_code == status and field in res.json()["error"]["fields"]


def test_too_few_verified_facts(fake_tmdb):  # R5-08
    Catalog(fake_tmdb, {1: BASE[1]})
    res = get()
    assert (res.status_code, res.json()["error"]["code"]) == (409, "QUIZ_FACTS_INSUFFICIENT")


def test_tmdb_outage_is_not_a_lack_of_facts(films):  # R5-09
    films.fake.route("/discover/movie", (503, {}))
    assert get().json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    films.install()
    for movie_id in BASE:
        films.fake.route(f"/movie/{movie_id}", (503, {}))
    res = get()
    assert res.status_code == 503 and res.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"


def test_search_outage_is_not_a_lack_of_facts(films):  # R5-09 (identity checks)
    films.fake.route("/search/movie", (503, {}))
    res = get()
    assert res.status_code == 503 and res.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"


def test_lookups_are_bounded_and_cached(films):
    assert get().status_code == 200
    details_calls = sum(films.fake.count(f"/movie/{i}") for i in BASE)
    searches = films.fake.count("/search/movie")
    assert films.fake.count("/discover/movie") == 1 and details_calls <= qf.DETAIL_LIMIT
    assert searches <= len(BASE)  # at most one title search per verified film
    assert get().status_code == 200  # same pool: served from the cache
    assert films.fake.count("/discover/movie") == 1
    assert sum(films.fake.count(f"/movie/{i}") for i in BASE) == details_calls
    assert films.fake.count("/search/movie") == searches


def test_second_page_is_drawn_when_there_is_one(fake_tmdb):
    Catalog(fake_tmdb, dict(BASE))
    page1 = tmdb_page([listed(i, s) for i, s in BASE.items()], total_results=200)
    fake_tmdb.route("/discover/movie", page1)
    assert get().status_code == 200
    pages = sorted(int(p["page"]) for p in fake_tmdb.params("/discover/movie"))
    assert pages[0] == 1 and len(pages) == 2 and 2 <= pages[1] <= qf.POOL_PAGES


# --- readable options ----------------------------------------------------------------------

NBSP_NAME = "개릿 헤들런드"  # TMDB text may hold a no-break space


def test_options_are_readable_and_normalized(fake_tmdb):
    catalog = dict(BASE)
    catalog[9] = Spec(
        "썬더볼츠*",
        "2025-04-30",
        [28, 878],
        [(900, "Վաչե Թովմասյան")],
        [(901, "플로렌스 퓨"), (902, "세바스찬 스탠"), (903, "데이비드 하버")],
    )
    catalog[10] = Spec(
        "트론",
        "2010-12-10",
        [28, 878],
        [(910, "조셉 코신스키")],
        [(911, NBSP_NAME), (912, "제프 브리지스"), (913, "올리비아 와일드")],
    )
    Catalog(fake_tmdb, catalog)
    seen = collect()
    texts = {c["text"] for f in seen for c in f["candidates"]}
    assert "Վաչե Թովմասյան" not in texts and "썬더볼츠*" not in texts
    assert 9 not in {f["movie_id"] for f in seen}  # its title itself is not readable
    assert NBSP_NAME not in texts
    for fact in seen:
        assert all(" ".join(t.split()) == t for t in (c["text"] for c in fact["candidates"]))


# --- R1-01: every credited director and cast member counts --------------------------------


def credits_of(spec: Spec) -> qf.Credits:
    return qf.read_credits(details(1, spec)["credits"])


def test_unreadable_codirector_still_counts(fake_tmdb):  # D-04
    catalog = dict(BASE)
    catalog[11] = Spec(
        "헥스",
        "2025-11-26",
        [28, 878],
        [(1100, "제이슨 핸드"), (1101, "ฝน วีระสุนทร")],
        [(1110, "배우 하나"), (1111, "นักแสดง"), (1112, "배우 셋")],
    )
    catalog[12] = Spec(
        "마녀",
        "2018-06-27",
        [28, 878],
        [(1200, "박훈정")],
        [(1201, "김다미"), (1111, "นักแสดง"), (1202, "조민수")],
    )
    Catalog(fake_tmdb, catalog)
    seen = collect(12)
    assert (11, "director") not in pairs(seen) and (11, "title") not in pairs(seen)
    texts = {c["text"] for f in seen for c in f["candidates"]}
    assert not texts & {"ฝน วีระสุนทร", "นักแสดง"}  # never an option, right or wrong
    for fact in seen:
        check_fact(fact, catalog)


NAMELESS = {"id": 200, "name": None, "original_name": None}


def test_nameless_codirector_is_still_a_director(fake_tmdb):  # D-03 (regression)
    spec = Spec(
        "쌍둥이 감독",
        "2016-05-05",
        [878, 18],
        [(100, "감독 에이"), NAMELESS],
        [(101, "배우 가"), (102, "배우 나"), (103, "배우 다")],
    )
    credits = credits_of(spec)
    assert set(credits.directors) == {100, 200}
    film = qf.Film(1, spec.title, spec.date, 2016, [878], credits)
    assert qf.sole_director(film) is None
    Catalog(fake_tmdb, {**BASE, 30: spec})
    seen = collect()
    assert (30, "director") not in pairs(seen) and (30, "title") not in pairs(seen)
    assert 30 in {f["movie_id"] for f in seen}  # the film itself is still used elsewhere


def test_repeated_director_credit_is_one_person(fake_tmdb):  # D-05
    spec = Spec(
        "한 감독",
        "2012-02-02",
        [878, 18],
        [(300, "감독 한"), {"id": 300, "name": None, "original_name": "Director Han"}],
        [(301, "배우 라"), (302, "배우 마"), (303, "배우 바")],
    )
    credits = credits_of(spec)
    assert list(credits.directors) == [300] and credits.directors[300].name == "감독 한"
    assert credits.directors[300].keys == {"감독 한", "director han"}
    Catalog(fake_tmdb, {**BASE, 31: spec})
    seen = collect(12)
    assert (31, "director") in pairs(seen)  # a sole director after all
    for fact in seen:
        check_fact(fact, {**BASE, 31: spec})


def test_nameless_director_is_never_an_option(fake_tmdb):  # D-06
    alone = Spec(
        "무명 감독",
        "2011-01-01",
        [878, 18],
        [NAMELESS],
        [(401, "배우 사"), (402, "배우 아"), (403, "배우 자")],
    )
    Catalog(fake_tmdb, {**BASE, 32: alone})
    seen = collect()
    assert (32, "director") not in pairs(seen) and (32, "title") not in pairs(seen)
    for fact in [f for f in seen if f["movie_id"] == 32 and f["category"] == "release_year"]:
        assert fact["credit_clue"].endswith(" 출연")  # never the nameless director
    for fact in seen:
        assert all(c["text"] and c["text"] != "None" for c in fact["candidates"])


def a01_catalog() -> dict[int, Spec]:
    """Outside the target's cast there are exactly three actors to use as wrong answers, and
    one of them (777) is in the target's cast without a name."""
    hidden = {"id": 777, "name": None, "original_name": None}
    return {
        40: Spec("숨은 출연", "2015-03-03", [878, 18], [(500, "감독 차")],
                 [(501, "배우 카"), (502, "배우 타"), (503, "배우 파"), hidden]),
        41: Spec("드러난 출연", "2016-03-03", [878, 18], [(510, "감독 하")],
                 [(777, "숨은 배우"), (501, "배우 카"), (502, "배우 타")]),
        42: Spec("겹친 출연", "2017-03-03", [878, 18], [(520, "감독 거")],
                 [(501, "배우 카"), (502, "배우 타"), (521, "배우 하나")]),
        43: Spec("또 겹친 출연", "2018-03-03", [878, 18], [(530, "감독 너")],
                 [(503, "배우 파"), (531, "배우 둘"), (777, "숨은 배우")]),
    }  # fmt: skip


def test_nameless_cast_member_is_never_a_wrong_answer(fake_tmdb):  # A-01 (regression)
    catalog = a01_catalog()
    assert 777 in qf.read_credits(details(40, catalog[40])["credits"]).cast
    Catalog(fake_tmdb, catalog)
    seen = collect(10)
    for fact in [f for f in seen if f["category"] == "actor" and f["movie_id"] == 40]:
        assert "숨은 배우" not in wrong(fact)
    # Without 777 only two actors are left outside the cast: no actor question for 40.
    assert (40, "actor") not in pairs(seen)


def test_cast_beyond_top_ten_is_never_a_wrong_answer(fake_tmdb):  # A-02
    # Outside the target's cast exactly three actors exist, one of them (699) billed 16th in
    # the target: with it banned, no actor question about the target can be made.
    extras = [(600 + i, f"단역 {i}") for i in range(12)] + [(699, "깜짝 출연")]
    catalog = {
        42: Spec("긴 출연진", "2015-04-04", [878, 18], [(610, "감독 더")],
                 [(601, "주연 하나"), (602, "주연 둘"), (603, "주연 셋"), *extras]),
        43: Spec("짧은 출연진", "2016-04-04", [878, 18], [(620, "감독 러")],
                 [(699, "깜짝 출연"), (601, "주연 하나"), (621, "배우 머")]),
        44: Spec("세 번째", "2017-04-04", [878, 18], [(630, "감독 버")],
                 [(602, "주연 둘"), (622, "배우 버"), (603, "주연 셋")]),
        45: Spec("네 번째", "2018-04-04", [878, 18], [(640, "감독 서")],
                 [(601, "주연 하나"), (602, "주연 둘"), (603, "주연 셋")]),
    }  # fmt: skip
    assert 699 in credits_of(catalog[42]).cast
    assert len(credits_of(catalog[42]).top_cast) == qf.MAX_CAST
    Catalog(fake_tmdb, catalog)
    seen = collect(10)
    assert (42, "actor") not in pairs(seen)
    for fact in [f for f in seen if f["category"] == "actor"]:
        check_fact(fact, catalog)


def test_same_actor_id_under_another_name_is_excluded(fake_tmdb):  # A-03
    target = Spec(
        "이름 표기",
        "2015-05-05",
        [878, 18],
        [(700, "감독 서")],
        [(701, "시고니 위버"), (702, "배우 어"), (703, "배우 저")],
    )
    other = Spec(
        "영문 표기",
        "2016-05-05",
        [878, 18],
        [(710, "감독 처")],
        [(701, "Sigourney Weaver"), (711, "배우 커"), (712, "배우 터")],
    )
    Catalog(fake_tmdb, {**BASE, 44: target, 45: other})
    for fact in [f for f in collect(15) if f["category"] == "actor" and f["movie_id"] == 44]:
        assert "Sigourney Weaver" not in wrong(fact)


def test_shared_display_name_makes_the_lead_ambiguous(fake_tmdb):  # A-04
    spec = Spec(
        "같은 이름",
        "2015-06-06",
        [878, 18],
        [(800, "감독 퍼")],
        [
            (801, "김배우"),
            (802, "배우 허"),
            (803, "배우 고"),
            {"id": 804, "name": "Kim", "original_name": "김배우", "order": 9},
        ],
    )
    film = qf.Film(46, spec.title, spec.date, 2015, [878], credits_of(spec))
    assert "김배우" not in {p.name for p in qf.lead_actors(film)}
    Catalog(fake_tmdb, {**BASE, 46: spec})
    for fact in [f for f in collect(12) if f["category"] == "actor" and f["movie_id"] == 46]:
        assert answer(fact) != "김배우"


@pytest.mark.parametrize(
    "crew_rows,cast_rows,director_ok,cast_ok",
    [
        ([{"id": "x", "name": "감독", "job": "Director"}], None, False, True),
        ([{"name": "감독", "job": "Director"}], None, False, True),
        (None, [{"name": "배우", "order": 0}], True, False),
        (None, [{"id": -1, "name": "배우", "order": 0}], True, False),
        (None, "not a list", True, False),
        ("not a list", None, False, True),
    ],
    ids=[
        "director-id-text",
        "director-no-id",
        "cast-no-id",
        "cast-bad-id",
        "cast-not-list",
        "crew-not-list",
    ],
)
def test_unreadable_credits_are_skipped_safely(
    fake_tmdb, crew_rows, cast_rows, director_ok, cast_ok
):  # A-05
    spec = Spec(
        "깨진 크레딧",
        "2015-07-07",
        [878, 18],
        [(900, "감독 노")],
        [(901, "배우 도"), (902, "배우 로"), (903, "배우 모")],
    )
    raw = details(47, spec)
    if crew_rows is not None:
        raw["credits"]["crew"] = (
            crew_rows if isinstance(crew_rows, str) else (raw["credits"]["crew"] + crew_rows)
        )
    if cast_rows is not None:
        raw["credits"]["cast"] = (
            cast_rows if isinstance(cast_rows, str) else (raw["credits"]["cast"] + cast_rows)
        )
    credits = qf.read_credits(raw["credits"])
    assert (credits.directors is not None) == director_ok and (credits.cast is not None) == cast_ok
    Catalog(fake_tmdb, {**BASE})
    fake_tmdb.route(
        "/discover/movie", tmdb_page([listed(i, s) for i, s in BASE.items()] + [listed(47, spec)])
    )
    fake_tmdb.route("/movie/47", raw)
    seen = collect(10)  # never a 502 for the whole quiz
    if not director_ok:
        assert (47, "director") not in pairs(seen) and (47, "title") not in pairs(seen)
    if not cast_ok:
        assert (47, "actor") not in pairs(seen)


# --- R1-02: which film the question is about -----------------------------------------------


def test_remake_with_another_year_keeps_title_and_year_questions(fake_tmdb):  # T-06
    twin = Spec(
        "듄",
        "1984-12-14",
        [878, 12],
        [(9000, "데이비드 린치")],
        [(9001, "카일 맥라클란"), (9002, "숀 영"), (9003, "프란체스카 애니스")],
    )
    Catalog(fake_tmdb, dict(BASE), {202: twin})
    seen = collect(12)
    dune = [f for f in seen if f["movie_id"] == 2]
    assert {"director", "actor", "genre"} & {f["category"] for f in dune}  # "듄"(2021) is clear
    for fact in dune:
        assert fact["release_year"] == 2021
        if fact["category"] == "release_year":  # 드니 빌뇌브 did not make the 1984 film
            assert fact["credit_clue"] in {
                "드니 빌뇌브 감독 연출",
                "티모시 샬라메 출연",
                "젠데이아 출연",
                "레베카 퍼거슨 출연",
            }
        check_fact(fact, BASE)
    assert fake_tmdb.count("/movie/202") <= 1  # one bounded look at the twin's credits


def test_remake_by_the_same_director_is_clued_by_an_actor(fake_tmdb):  # T-07
    twin = Spec(
        "듄",
        "2030-01-01",
        [878, 12],
        [(137, "드니 빌뇌브")],
        [(20, "티모시 샬라메"), (9011, "새 배우"), (9012, "또 다른 배우")],
    )
    Catalog(fake_tmdb, dict(BASE), {203: twin})
    for fact in [f for f in collect(15) if f["movie_id"] == 2]:
        if fact["category"] == "release_year":
            assert fact["credit_clue"] in {"젠데이아 출연", "레베카 퍼거슨 출연"}


def test_same_title_and_year_cannot_be_named_by_year(fake_tmdb):  # T-08
    twin = Spec(
        "듄",
        "2021-03-03",
        [99],
        [(9020, "다큐 감독")],
        [(9021, "출연자 가"), (9022, "출연자 나"), (9023, "출연자 다")],
    )
    Catalog(fake_tmdb, dict(BASE), {204: twin})
    dune = {f["category"] for f in collect(15) if f["movie_id"] == 2}
    assert not dune & {"director", "actor", "genre"}
    fake_tmdb.route("/movie/204", (503, {}))  # the twin's credits cannot be checked now
    from app.core.cache import cache

    cache.clear()
    dune = {f["category"] for f in collect(10) if f["movie_id"] == 2}
    assert not dune & {"director", "actor", "genre", "release_year"}


def test_clue_never_shows_an_option(fake_tmdb):  # T-04, T-10
    spec = Spec(
        "연도 감독",
        "2014-08-08",
        [878, 18],
        [(950, "2014년생 감독")],
        [(951, "배우 보"), (952, "배우 소"), (953, "배우 오")],
    )
    Catalog(fake_tmdb, {**BASE, 48: spec})
    for fact in [f for f in collect(15) if f["movie_id"] == 48]:
        if fact["category"] == "release_year":
            assert "2014년" not in fact["credit_clue"] and fact["credit_clue"].endswith(" 출연")
        check_fact(fact, {**BASE, 48: spec})


def test_no_two_facts_ask_the_same_question(fake_tmdb):  # T-13
    # Only 50 and 51 have a sole director, the same one, in the same year: their title
    # clues would read the same, so at most one title question is made.
    co = [(9601, "공동 감독 가"), (9602, "공동 감독 나")]
    catalog = {
        50: Spec("쌍둥이 하나", "2020-01-01", [878, 18], [(960, "같은 감독")],
                 [(961, "배우 조"), (962, "배우 초"), (963, "배우 코")]),
        51: Spec("쌍둥이 둘", "2020-06-01", [878, 18], [(960, "같은 감독")],
                 [(964, "배우 토"), (965, "배우 포"), (966, "배우 호")]),
        **{52 + i: Spec(f"공동 작품 {i}", f"201{i}-02-02", [878, 18], co,
                        [(970 + 3 * i + j, f"배우 {i}-{j}") for j in range(3)])
           for i in range(3)},
    }  # fmt: skip
    Catalog(fake_tmdb, catalog)
    for _ in range(10):
        facts = get().json()["facts"]
        clues = [f["title_clue"] for f in facts if f["title_clue"]]
        assert clues and len(clues) == len(set(clues))
        keys = [(f["category"], f["movie_title"], f["release_year"], f["credit_clue"])
                for f in facts if f["category"] != "title"]  # fmt: skip
        assert len(keys) == len(set(keys))


# --- R1-03: R5 again on the detail ----------------------------------------------------------


@pytest.mark.parametrize(
    "detail,allowed",
    [
        ({}, True),
        ({"poster_path": None}, False),
        ({"overview": "English only."}, False),
        ({"vote_count": 99}, False),
        ({"vote_count": 100}, True),
    ],
    ids=[
        "R5-01-both-pass",
        "R5-02-no-poster",
        "R5-03-no-korean",
        "R5-04-99-votes",
        "R5-05-100-votes",
    ],
)
def test_detail_is_checked_again(fake_tmdb, detail, allowed):
    spec = Spec(
        "상세 확인",
        "2015-09-09",
        [878, 18],
        [(970, "감독 진")],
        [(971, "배우 진"), (972, "배우 친"), (973, "배우 킨")],
        detail=detail,
    )
    Catalog(fake_tmdb, {**BASE, 60: spec})
    used = {f["movie_id"] for f in collect(10)}
    assert (60 in used) == allowed


def test_detail_genre_change_drops_the_film_from_a_genre_quiz(fake_tmdb):  # R5-06
    spec = Spec(
        "장르 변경",
        "2015-10-10",
        [878, 18],
        [(980, "감독 빈")],
        [(981, "배우 빈"), (982, "배우 린"), (983, "배우 민")],
        detail={"genres": [{"id": 18, "name": "드라마"}]},
    )
    Catalog(fake_tmdb, {**BASE, 61: spec})
    seen = collect(8, {"mode": "genre", "genre_id": 878, "count": 5})
    assert 61 not in {f["movie_id"] for f in seen}


def test_adult_detail_is_excluded(fake_tmdb):  # R5-07
    spec = Spec(
        "성인 상세",
        "2015-11-11",
        [878, 18],
        [(990, "감독 성")],
        [(991, "배우 성"), (992, "배우 정"), (993, "배우 형")],
        detail={"adult": True},
    )
    Catalog(fake_tmdb, {**BASE, 62: spec})
    assert 62 not in {f["movie_id"] for f in collect(8)}


def test_detail_rejections_leave_too_few_facts(fake_tmdb):  # R5-08
    bad = {
        i: Spec(s.title, s.date, s.genres, s.directors, s.cast, detail={"vote_count": 99})
        for i, s in BASE.items()
    }
    Catalog(fake_tmdb, bad)
    res = get()
    assert (res.status_code, res.json()["error"]["code"]) == (409, "QUIZ_FACTS_INSUFFICIENT")


# --- unit checks of the building blocks ---------------------------------------------------


def test_year_clue_prefers_the_director_and_checks_twins():
    spec = BASE[2]
    film = qf.Film(2, spec.title, spec.date, 2021, spec.genres, credits_of(spec))
    lynch = qf.read_credits(
        details(202, Spec("듄", "1984-12-14", [878], [(9000, "데이비드 린치")], [(9001, "카일")]))[
            "credits"
        ]
    )
    ctx = qf.Context(
        random.Random(1), [film], NAMES, None, {2: [{"id": 202, "year": 1984}]}, {202: lynch}
    )
    assert qf.year_clue(film, ctx) == "드니 빌뇌브 감독 연출"
    assert (
        qf.Context(random.Random(1), [film], NAMES, None, {2: None}).told_apart_by_year(film)
        is False
    )


def test_title_search_asks_for_original_release_dates(films):
    assert get().status_code == 200
    searches = films.fake.params("/search/movie")
    assert searches and all("region" not in p for p in searches)  # KR dates would differ


def test_watched_mode_asks_only_about_the_users_titles(films, mail, mapping):  # noqa: F811 (fixture)
    from tests.conftest import onboarded_client
    from tests.test_movies import user_id
    from tests.test_report import seed, watched_on

    client = onboarded_client(mail)
    cookie = {"Cookie": f"foglio_session={client.cookies.get('foglio_session')}"}
    watched = (1, 2, 3, 5, 6)
    params = {"mode": "watched", "count": 5}
    assert get(params).status_code == 401  # no session: nobody's list
    uid = user_id(client)
    for movie_id in watched[:4]:
        seed(movie_id)
        watched_on(uid, movie_id, "2026-01-01")
    res = get(params, headers={**GAME, **cookie})
    assert (res.status_code, res.json()["error"]["code"]) == (409, "NOT_ENOUGH_WATCHED")
    seed(watched[4])
    watched_on(uid, watched[4], "2026-01-02")
    for _ in range(3):
        facts = get(params, headers={**GAME, **cookie}).json()["facts"]
        assert facts and {f["movie_id"] for f in facts} <= set(watched)
    assert not films.fake.params("/discover/movie")  # the watched list, not discover
