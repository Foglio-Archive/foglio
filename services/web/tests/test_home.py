"""FGL-06: GET /api/home/sections/{section} (03 §4.1 SectionPage)."""

import json

import pytest
from sqlalchemy import select, update

from app.core import clock as clock_module
from app.core.cache import cache
from app.core.db import SessionLocal
from app.models import FavoriteArtist, Genre, Movie, Person, Provider
from tests.conftest import new_client, onboarded_client, register, tmdb_movie, tmdb_page
from tests.test_movies import add_record, user_id

SECTIONS = ("popular", "my_ott", "trending", "taste", "now_playing", "upcoming", "artists",
            "genres", "classics", "curation")  # fmt: skip
PAGE_KEYS = {"section", "state", "items", "page", "page_size", "total", "total_pages",
             "has_next", "truncated"}  # fmt: skip
EXTRA_KEYS = {"rank", "reason", "kr_release_date", "related_artists"}
QUERY = {"genres": "genre_id=878", "curation": "theme_id=space"}

VERIFIED = {"netflix": [8], "wavve": [356], "disney_plus": [337], "watcha": [97],
            "tving": [1883], "apple_tv": [350], "prime_video": [119]}  # fmt: skip


@pytest.fixture
def mapping():
    """The FGL-05 verified KR mapping (coupang_play stays off); restored afterwards."""
    with SessionLocal() as db:
        saved = {p.code: (p.tmdb_provider_ids_json, p.available_for_filter) for p in
                 db.scalars(select(Provider))}  # fmt: skip
        for code, ids in VERIFIED.items():
            db.execute(
                update(Provider)
                .where(Provider.code == code)
                .values(tmdb_provider_ids_json=json.dumps(ids), available_for_filter=1)
            )
        db.commit()
    yield
    with SessionLocal() as db:
        for code, (ids, available) in saved.items():
            db.execute(
                update(Provider)
                .where(Provider.code == code)
                .values(tmdb_provider_ids_json=ids, available_for_filter=available)
            )
        db.commit()


@pytest.fixture
def client(mail, fake_tmdb, mapping):
    return onboarded_client(mail, providers=("netflix", "wavve"), genres=(878,))


def url(section: str, query: str = "") -> str:
    q = "&".join(p for p in (QUERY.get(section, ""), query) if p)
    return f"/api/home/sections/{section}" + (f"?{q}" if q else "")


def offers(**kinds) -> dict:
    """KR watch/providers: offers(flatrate=[8], buy=[356])."""
    return {"results": {"KR": {k: [{"provider_id": i} for i in ids] for k, ids in kinds.items()}}}


def kr_dates(*entries, country="KR") -> dict:
    return {
        "results": [
            {
                "iso_3166_1": country,
                "release_dates": [
                    {"type": t, "release_date": f"{d}T00:00:00.000Z", "certification": ""}
                    for t, d in entries
                ],
            }
        ]
    }


def credits(cast=(), crew=()) -> dict:
    return {
        "cast": [tmdb_movie(i, character="역") for i in cast],
        "crew": [tmdb_movie(i, job=job) for i, job in crew],
    }


def add_person(person_id: int, name: str) -> None:
    now = clock_module.to_db(clock_module.now())
    with SessionLocal() as db:
        if db.get(Person, person_id) is None:
            db.add(Person(id=person_id, name=name, profile_path=f"/pf{person_id}.jpg",
                          metadata_updated_at=now))  # fmt: skip
            db.commit()


def add_favorite(uid: str, person_id: int, name: str, added_at: str) -> None:
    add_person(person_id, name)
    with SessionLocal() as db:
        db.add(FavoriteArtist(user_id=uid, person_id=person_id, added_at=added_at))
        db.commit()


def ids(body: dict) -> list[int]:
    return [m["id"] for m in body["items"]]


def route_everything(fake) -> None:
    page = tmdb_page([tmdb_movie(i) for i in (1, 2, 3)])
    for path in ("/movie/popular", "/movie/now_playing", "/movie/top_rated", "/discover/movie",
                 "/movie/upcoming", "/trending/movie/day"):  # fmt: skip
        fake.route(path, page)
    for i in (1, 2, 3):
        fake.route(f"/movie/{i}/watch/providers", offers(flatrate=[8]))
        fake.route(f"/movie/{i}/release_dates", kr_dates((3, "2026-12-20")))
    fake.route("/person/7/movie_credits", credits(cast=(1, 2), crew=((3, "Director"),)))


# --- 1, 2: every section, access control ----------------------------------------------------


@pytest.mark.parametrize("section", SECTIONS)
def test_every_section_returns_a_section_page(client, fake_tmdb, section):
    route_everything(fake_tmdb)
    add_favorite(user_id(client), 7, "감독 칠", "2026-12-10T00:00:00.000000Z")
    response = client.get(url(section))
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == PAGE_KEYS
    assert body["section"] == section and body["state"] == "normal" and body["items"]
    assert EXTRA_KEYS <= set(body["items"][0])
    assert response.headers["cache-control"] == "no-store"


def test_login_and_onboarding_required(mail, fake_tmdb):
    anonymous = new_client()
    for section in SECTIONS:
        assert anonymous.get(url(section)).json()["error"]["code"] == "AUTH_REQUIRED"
    pending = new_client()
    register(pending, mail)
    response = pending.get(url("popular"))
    assert response.status_code == 409 and response.json()["error"]["code"] == "ONBOARDING_REQUIRED"
    assert fake_tmdb.calls == []


# --- 3: validation ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path, status, field",
    [
        ("/api/home/sections/footer", 422, None),
        ("/api/home/sections/popular?page=0", 422, None),
        ("/api/home/sections/popular?page_size=51", 422, None),
        ("/api/home/sections/trending?period=month", 422, None),
        ("/api/home/sections/curation?theme_id=bogus", 422, None),
        ("/api/home/sections/genres?genre_id=abc", 422, None),
        ("/api/home/sections/genres?genre_id=0", 422, None),
        ("/api/home/sections/my_ott?provider_codes=netflix,,wavve", 422, None),
        ("/api/home/sections/popular?period=day", 400, "period"),
        ("/api/home/sections/trending?provider_codes=netflix", 400, "provider_codes"),
        ("/api/home/sections/genres?genre_id=878&theme_id=space", 400, "theme_id"),
        ("/api/home/sections/classics?genre_id=878", 400, "genre_id"),
        ("/api/home/sections/genres", 400, "genre_id"),
        ("/api/home/sections/curation", 400, "theme_id"),
        ("/api/home/sections/genres?genre_id=99999", 400, "genre_id"),
        ("/api/home/sections/my_ott?provider_codes=disney_plus", 400, "provider_codes"),
        ("/api/home/sections/my_ott?provider_codes=bogus", 400, "provider_codes"),
    ],
)
def test_invalid_section_and_queries(client, fake_tmdb, path, status, field):
    response = client.get(path)
    assert response.status_code == status
    error = response.json()["error"]
    assert error["code"] == ("VALIDATION_ERROR" if status == 422 else "INVALID_QUERY")
    if field:
        assert field in error["fields"]
    assert fake_tmdb.calls == []


# --- 4, 5, 6: paging, home vs more, dedupe ---------------------------------------------------


def top_rated_pages(fake, pages=5, per_page=20, total_pages=30):
    def respond(params):
        n = int(params["page"])
        movies = [tmdb_movie(n * 100 + i, vote_average=9 - (n * 100 + i) / 1000)
                  for i in range(per_page)]  # fmt: skip
        if n == 2:
            movies.append(tmdb_movie(100, vote_average=9 - 0.1))  # repeated id across pages
        return {"page": n, "results": movies, "total_pages": total_pages, "total_results": 600}

    fake.route("/movie/top_rated", respond)


def test_pagination_is_stable_and_has_no_overlap(client, fake_tmdb):
    top_rated_pages(fake_tmdb)
    whole = client.get(url("classics", "page_size=50")).json()
    second = client.get(url("classics", "page_size=50&page=2")).json()
    assert len(ids(whole)) == 50 and len(ids(second)) == 50
    assert not set(ids(whole)) & set(ids(second))
    assert len(set(ids(whole) + ids(second))) == 100  # 5 pages x 20, duplicate id 100 dropped
    ratings = [m["rating"] for m in whole["items"] + second["items"]]
    assert ratings == sorted(ratings, reverse=True)
    assert whole["truncated"] is True and whole["total"] is None  # 30 pages, 5 scanned
    assert whole["has_next"] is True and second["has_next"] is False
    assert client.get(url("classics", "page_size=50")).json() == whole  # same order again
    assert client.get(url("classics", "page_size=50&page=3")).json()["items"] == []


@pytest.mark.parametrize("section", ["popular", "trending", "classics", "my_ott", "upcoming"])
def test_home_row_is_the_head_of_the_more_page(client, fake_tmdb, section):
    movies = [tmdb_movie(i) for i in range(1, 31)]
    for path in ("/movie/popular", "/movie/top_rated", "/discover/movie", "/movie/upcoming"):
        fake_tmdb.route(path, lambda p: tmdb_page(movies[(int(p["page"]) - 1) * 20 :][:20],
                                                  int(p["page"]), 30))  # fmt: skip
    fake_tmdb.route("/trending/movie/day", tmdb_page(movies[:20]))
    for i in range(1, 31):
        fake_tmdb.route(f"/movie/{i}/watch/providers", offers(flatrate=[8]))
        fake_tmdb.route(f"/movie/{i}/release_dates", kr_dates((3, f"2026-12-{i % 20 + 10}")))
    home = client.get(url(section, "page_size=5")).json()
    more = client.get(url(section, "page_size=20")).json()
    assert ids(home) == ids(more)[:5]
    assert home["items"] == more["items"][:5]


def test_duplicate_movie_ids_are_removed(client, fake_tmdb):
    fake_tmdb.route("/movie/popular", tmdb_page([tmdb_movie(i) for i in (1, 2, 1, 3, 2)]))
    assert ids(client.get(url("popular")).json()) == [1, 2, 3]
    fake_tmdb.route("/trending/movie/day", tmdb_page([tmdb_movie(i) for i in (5, 5, 6)]))
    assert ids(client.get(url("trending")).json()) == [5, 6]


# --- 7: trending -----------------------------------------------------------------------------


def test_trending_top_ten_with_fixed_ranks(client, fake_tmdb):
    fake_tmdb.route("/trending/movie/day", tmdb_page([tmdb_movie(i) for i in range(101, 121)]))
    fake_tmdb.route("/trending/movie/week", tmdb_page([tmdb_movie(i) for i in range(201, 221)]))
    day = client.get(url("trending")).json()  # default period: day
    assert ids(day) == list(range(101, 111))
    assert [m["rank"] for m in day["items"]] == list(range(1, 11))
    assert (day["total"], day["has_next"], day["truncated"]) == (10, False, False)
    second = client.get(url("trending", "period=day&page=2&page_size=5")).json()
    assert [(m["id"], m["rank"]) for m in second["items"]] == [(106 + i, 6 + i) for i in range(5)]
    week = client.get(url("trending", "period=week")).json()
    assert ids(week) == list(range(201, 211)) and week["items"][0]["rank"] == 1
    assert fake_tmdb.params("/trending/movie/week")[0]["language"] == "ko-KR"


# --- 8-12: my OTT ----------------------------------------------------------------------------


def ott_catalog(fake, availability: dict[int, dict]) -> None:
    fake.route("/discover/movie", tmdb_page([tmdb_movie(i) for i in availability]))
    for movie_id, kr in availability.items():
        fake.route(f"/movie/{movie_id}/watch/providers", kr)


def test_my_ott_is_per_user_or_and_flatrate_only(mail, fake_tmdb, mapping):
    ott_catalog(fake_tmdb, {
        1: offers(flatrate=[8]),            # netflix
        2: offers(flatrate=[356]),          # wavve
        3: offers(flatrate=[337]),          # disney+
        4: offers(buy=[356], rent=[8]),     # rent / buy only
        5: offers(flatrate=[1796]),         # Netflix with Ads: not mapped
        6: offers(flatrate=[8, 337]),
    })  # fmt: skip
    a = onboarded_client(mail, providers=("netflix", "wavve"))
    b = onboarded_client(mail, providers=("disney_plus",))
    assert ids(a.get(url("my_ott")).json()) == [1, 2, 6]  # OR, TMDB order
    assert ids(b.get(url("my_ott")).json()) == [3, 6]
    assert ids(a.get(url("my_ott", "provider_codes=wavve")).json()) == [2]
    discover = fake_tmdb.params("/discover/movie")
    assert {p["with_watch_providers"] for p in discover} == {"8|356", "337", "356"}
    assert all(p["watch_region"] == "KR" and p["with_watch_monetization_types"] == "flatrate"
               for p in discover)  # fmt: skip


def test_my_ott_without_usable_subscription(mail, fake_tmdb, mapping):
    cases = [
        ((), ""),
        (("coupang_play",), ""),
        (("coupang_play", "netflix"), "provider_codes=coupang_play"),
    ]
    for providers, query in cases:
        body = onboarded_client(mail, providers=providers).get(url("my_ott", query)).json()
        assert body["state"] == "no_subscriptions" and body["items"] == []
        assert (body["total"], body["truncated"]) == (0, False)
    assert fake_tmdb.count("/discover/movie") == 0


def test_my_ott_stops_checking_once_the_page_is_full(client, fake_tmdb):
    def page(params):
        n = int(params["page"])
        return tmdb_page([tmdb_movie(n * 100 + i) for i in range(20)], n, total_results=400)

    fake_tmdb.route("/discover/movie", page)
    for n in range(1, 6):
        for i in range(20):
            kr = offers(flatrate=[8]) if i % 2 == 0 else offers(buy=[8])
            fake_tmdb.route(f"/movie/{n * 100 + i}/watch/providers", kr)
    first = client.get(url("my_ott", "page_size=10")).json()
    assert ids(first) == [100 + 2 * i for i in range(10)]
    assert first["has_next"] is True and first["total"] is None and first["truncated"] is False
    assert fake_tmdb.count("/discover/movie") == 2  # page 1 has 10; the 11th (has_next) is on 2
    second = client.get(url("my_ott", "page_size=10&page=2")).json()
    assert ids(second) == [200 + 2 * i for i in range(10)]
    assert not set(ids(first)) & set(ids(second))
    last = client.get(url("my_ott", "page_size=50")).json()  # needs all 5 pages
    assert len(ids(last)) == 50 and last["truncated"] is True and last["total"] is None


def test_my_ott_complete_scan_has_exact_total(client, fake_tmdb):
    ott_catalog(fake_tmdb, {1: offers(flatrate=[8]), 2: offers(buy=[8]), 3: offers(flatrate=[356])})
    body = client.get(url("my_ott")).json()
    assert ids(body) == [1, 3] and (body["total"], body["total_pages"]) == (2, 1)
    assert body["truncated"] is False and body["state"] == "normal"


# --- 13-16: taste ----------------------------------------------------------------------------


def test_taste_from_preferred_genres(client, fake_tmdb):
    fake_tmdb.route("/discover/movie", tmdb_page([tmdb_movie(1, genre_ids=[878, 18])]))
    body = client.get(url("taste")).json()
    assert ids(body) == [1] and body["items"][0]["reason"] == "선호 장르: SF"
    params = fake_tmdb.params("/discover/movie")[0]
    assert params["with_genres"] == "878" and params["vote_count.gte"] == "100"
    assert fake_tmdb.count("/discover/movie") == 1  # 1 page reported, no more requested


def test_taste_from_high_personal_ratings(mail, fake_tmdb, mapping):
    client = onboarded_client(mail, providers=("netflix",), genres=())
    uid = user_id(client)
    add_record(uid, 900, "watched", rating_half=9)  # 4.5: seed
    add_record(uid, 901, "watched", rating_half=6)  # 3.0: not a seed
    with SessionLocal() as db:
        db.execute(update(Movie).where(Movie.id == 900).values(title="인터스텔라"))
        db.commit()
    fake_tmdb.route("/movie/900/recommendations", tmdb_page([tmdb_movie(11), tmdb_movie(12)]))
    body = client.get(url("taste")).json()
    assert ids(body) == [11, 12]
    assert body["items"][0]["reason"] == "높게 평가한 영화: 인터스텔라"
    assert fake_tmdb.count("/movie/901/recommendations") == 0
    assert fake_tmdb.count("/discover/movie") == 0  # no preferred genres


def test_taste_interleaves_sources_and_excludes_watched(client, fake_tmdb):
    uid = user_id(client)
    add_record(uid, 900, "watched", rating_half=10)
    add_record(uid, 12, "watched")  # already seen: never recommended
    fake_tmdb.route("/movie/900/recommendations", tmdb_page([tmdb_movie(i) for i in (11, 12, 13)]))
    fake_tmdb.route("/discover/movie", tmdb_page([tmdb_movie(i) for i in (21, 11, 22)]))
    body = client.get(url("taste")).json()
    assert ids(body) == [11, 21, 13, 22]
    assert body["items"][0]["reason"].startswith("높게 평가한 영화")
    assert body["items"][1]["reason"] == "선호 장르: SF"


def test_watched_titles_are_left_out_of_classics(client, fake_tmdb):
    fake_tmdb.route("/movie/top_rated", tmdb_page([tmdb_movie(i) for i in (1, 2, 3)]))
    add_record(user_id(client), 2, "watched")
    add_record(user_id(client), 3, "bookmarked")  # bookmarked is not watched
    assert ids(client.get(url("classics")).json()) == [1, 3]


def test_no_preferences(mail, fake_tmdb, mapping):
    client = onboarded_client(mail, providers=("netflix",), genres=())
    add_record(user_id(client), 900, "watched", rating_half=7)  # 3.5: below the seed rating
    for section in ("taste", "artists"):
        body = client.get(url(section)).json()
        assert body["state"] == "no_preferences" and body["items"] == [] and body["total"] == 0
    assert [c for c in fake_tmdb.calls if c[0] != "/configuration"] == []


# --- 17: upcoming ----------------------------------------------------------------------------


def test_upcoming_uses_kr_theatrical_date_and_kst_today(client, fake_tmdb, clock):
    fake_tmdb.route("/movie/upcoming", tmdb_page([tmdb_movie(i) for i in range(1, 7)]))
    fake_tmdb.route("/movie/1/release_dates", kr_dates((3, "2026-12-10")))  # today (KST)
    fake_tmdb.route("/movie/2/release_dates", kr_dates((3, "2026-12-09")))  # already out
    fake_tmdb.route("/movie/3/release_dates", kr_dates((3, "2026-12-24"), (2, "2026-12-12")))
    fake_tmdb.route("/movie/4/release_dates", kr_dates((3, "2026-12-15"), country="US"))
    fake_tmdb.route("/movie/5/release_dates", kr_dates((2, "2026-12-11")))  # limited only
    fake_tmdb.route("/movie/6/release_dates", kr_dates((3, "2026-12-11")))
    clock.t = clock.t.replace(hour=14, minute=59, second=59)  # 23:59:59 KST, Dec 10
    body = client.get(url("upcoming")).json()
    assert [(m["id"], m["kr_release_date"]) for m in body["items"]] == [
        (1, "2026-12-10"), (6, "2026-12-11"), (3, "2026-12-24")]  # fmt: skip
    assert (body["total"], body["truncated"]) == (3, False)
    clock.advance(seconds=1)  # 00:00:00 KST, Dec 11
    assert ids(client.get(url("upcoming")).json()) == [6, 3]


def test_upcoming_lookup_failure_is_not_a_missing_date(client, fake_tmdb):
    fake_tmdb.route("/movie/upcoming", tmdb_page([tmdb_movie(1), tmdb_movie(2)]))
    fake_tmdb.route("/movie/1/release_dates", kr_dates((3, "2026-12-20")))
    fake_tmdb.route("/movie/2/release_dates", (503, {}))
    body = client.get(url("upcoming")).json()
    assert ids(body) == [1] and body["truncated"] is True and body["total"] is None
    fake_tmdb.route("/movie/1/release_dates", (503, {}))
    cache.clear()  # movie 1's earlier success is cached for an hour
    response = client.get(url("upcoming"))
    assert response.status_code == 503  # all lookups failed: not "nothing upcoming"


# --- 18: artists -----------------------------------------------------------------------------


def test_artists_merge_movies_and_stay_per_user(mail, fake_tmdb, mapping):
    a = onboarded_client(mail, providers=("netflix",))
    b = onboarded_client(mail, providers=("netflix",))
    add_favorite(user_id(a), 7, "감독 칠", "2026-12-10T00:00:00.000000Z")
    add_favorite(user_id(a), 8, "배우 팔", "2026-12-10T00:00:01.000000Z")
    add_favorite(user_id(b), 9, "배우 구", "2026-12-10T00:00:00.000000Z")
    fake_tmdb.route(
        "/person/7/movie_credits",
        credits(cast=(1,), crew=((1, "Director"), (2, "Director"), (3, "Writer"))),
    )
    fake_tmdb.route("/person/8/movie_credits", credits(cast=(2, 4)))
    fake_tmdb.route("/person/9/movie_credits", credits(cast=(5,)))  # fmt: skip
    body = a.get(url("artists")).json()
    assert ids(body) == [4, 2, 1]  # popularity order; 3 = writer only (not director/actor)
    by_id = {m["id"]: m["related_artists"] for m in body["items"]}
    assert [(p["id"], p["roles"]) for p in by_id[2]] == [(8, ["actor"]), (7, ["director"])]
    assert [(p["id"], p["roles"]) for p in by_id[1]] == [(7, ["director", "actor"])]
    assert by_id[1][0]["name"] == "감독 칠" and by_id[1][0]["profile_url"].endswith("/pf7.jpg")
    assert ids(b.get(url("artists")).json()) == [5]
    assert fake_tmdb.count("/person/9/movie_credits") == 1


# --- 19, 20: genres and themes ---------------------------------------------------------------


def test_every_catalog_genre_is_accepted(client, fake_tmdb):
    fake_tmdb.route("/discover/movie", tmdb_page([tmdb_movie(1)]))
    with SessionLocal() as db:
        genre_ids = sorted(db.scalars(select(Genre.id)))
    assert len(genre_ids) == 19
    for gid in genre_ids:
        assert client.get(f"/api/home/sections/genres?genre_id={gid}").status_code == 200
    assert [p["with_genres"] for p in fake_tmdb.params("/discover/movie")] == list(
        map(str, genre_ids)
    )


@pytest.mark.parametrize(
    "theme, expected",
    [
        ("lingering", {"with_genres": "18", "vote_average.gte": "7.5"}),
        ("space", {"with_keywords": "9882|3801|14626"}),
        ("visual", {"with_genres": "14|16|12", "vote_average.gte": "7.5"}),
    ],
)
def test_curation_themes_use_server_rules(client, fake_tmdb, theme, expected):
    fake_tmdb.route("/discover/movie", tmdb_page([tmdb_movie(1)]))
    body = client.get(f"/api/home/sections/curation?theme_id={theme}").json()
    assert body["state"] == "normal" and body["items"][0]["reason"]
    params = fake_tmdb.params("/discover/movie")[0]
    assert expected.items() <= params.items()
    assert params["include_adult"] == "false" and params["language"] == "ko-KR"


# --- 21, 22, 24: failures, empty, no caching of failures -------------------------------------


@pytest.mark.parametrize(
    "response, status, code",
    [((503, {}), 503, "UPSTREAM_UNAVAILABLE"), ((200, b"not json"), 502, "UPSTREAM_ERROR"),
     ({"results": "oops"}, 502, "UPSTREAM_ERROR"), ({"results": [], "total_results": -1}, 502,
                                                    "UPSTREAM_ERROR")],
)  # fmt: skip
def test_upstream_failures_are_errors_not_empty(client, fake_tmdb, response, status, code):
    fake_tmdb.route("/movie/popular", response)
    result = client.get(url("popular"))
    assert result.status_code == status and result.json()["error"]["code"] == code
    fake_tmdb.route("/trending/movie/day", tmdb_page([tmdb_movie(1)]))  # other sections still work
    assert client.get(url("trending")).status_code == 200


def test_my_ott_outage_versus_partial_versus_empty(client, fake_tmdb):
    ott_catalog(fake_tmdb, {1: (503, {}), 2: (503, {})})
    assert client.get(url("my_ott")).status_code == 503
    cache.clear()  # each scenario gets a fresh discover page
    ott_catalog(fake_tmdb, {3: offers(flatrate=[8]), 4: (503, {})})
    partial = client.get(url("my_ott")).json()
    assert ids(partial) == [3] and partial["truncated"] is True and partial["total"] is None
    cache.clear()
    ott_catalog(fake_tmdb, {5: offers(buy=[8]), 6: offers(rent=[356])})
    empty = client.get(url("my_ott")).json()
    assert empty["state"] == "empty" and (empty["total"], empty["truncated"]) == (0, False)


def test_normal_empty_section(client, fake_tmdb):
    fake_tmdb.route("/movie/now_playing", tmdb_page([]))
    body = client.get(url("now_playing")).json()
    assert body["state"] == "empty" and body["items"] == [] and body["total"] == 0


def test_failures_are_not_cached(client, fake_tmdb):
    fake_tmdb.route("/movie/popular", *[(503, {})] * 3, tmdb_page([tmdb_movie(1)]))
    assert client.get(url("popular")).status_code == 503
    assert ids(client.get(url("popular")).json()) == [1]  # retried upstream, not a cached error


# --- 23, 25: cache and isolation -------------------------------------------------------------


def test_cache_hit_and_expiry(client, fake_tmdb, clock):
    fake_tmdb.route("/movie/popular", tmdb_page([tmdb_movie(1)]))
    client.get(url("popular"))
    client.get(url("popular", "page_size=10"))  # same TMDB page: cache hit
    assert fake_tmdb.count("/movie/popular") == 1
    clock.advance(seconds=301)  # list TTL 5 min
    client.get(url("popular"))
    assert fake_tmdb.count("/movie/popular") == 2


def test_personal_fields_never_leak_between_users(mail, fake_tmdb, mapping):
    fake_tmdb.route("/movie/popular", tmdb_page([tmdb_movie(1), tmdb_movie(2)]))
    a = onboarded_client(mail, providers=("netflix",))
    b = onboarded_client(mail, providers=("netflix",))
    add_record(user_id(a), 1, "watched", rating_half=9)
    add_record(user_id(b), 2, "bookmarked")
    mine = {m["id"]: m for m in a.get(url("popular")).json()["items"]}
    theirs = {m["id"]: m for m in b.get(url("popular")).json()["items"]}
    assert (mine[1]["watched"], mine[1]["personal_rating"], mine[2]["bookmarked"]) == (
        True, 4.5, False)  # fmt: skip
    assert (theirs[1]["watched"], theirs[1]["personal_rating"], theirs[2]["bookmarked"]) == (
        False, None, True)  # fmt: skip
    assert fake_tmdb.count("/movie/popular") == 1  # shared TMDB data, personal fields per user


def test_reads_write_nothing(client, fake_tmdb):
    route_everything(fake_tmdb)
    with SessionLocal() as db:
        before = db.query(Movie).count()
    for section in SECTIONS:
        client.get(url(section))
    with SessionLocal() as db:
        assert db.query(Movie).count() == before


def test_openapi_lists_the_section_route(client):
    schema = client.get("/openapi.json").json()
    params = {
        p["name"] for p in schema["paths"]["/api/home/sections/{section}"]["get"]["parameters"]
    }
    assert {"section", "page", "page_size", "period", "provider_codes", "genre_id",
            "theme_id"} <= params  # fmt: skip


# --- FGL-06-R1 -------------------------------------------------------------------------------


def test_home_popular_never_repeats_a_title_across_pages(client, fake_tmdb):
    first = [tmdb_movie(i) for i in range(1, 21)]
    second = [tmdb_movie(i) for i in (19, 20, *range(21, 39))]
    fake_tmdb.route(
        "/movie/popular",
        lambda p: tmdb_page(first if p["page"] == "1" else second, int(p["page"]), 40),
    )
    pages = [client.get(url("popular", f"page={n}&page_size=10")).json() for n in (1, 2, 3, 4)]
    seen = [i for body in pages for i in ids(body)]
    assert seen == list(range(1, 39)) and pages[-1]["has_next"] is False
    more = client.get(url("popular", "page_size=20&page=2")).json()
    assert ids(more) == list(range(21, 39))  # the "more" page continues the same sequence


@pytest.mark.parametrize(
    ("kr", "status"),
    [
        ({"results": {}}, 200),  # nothing listed for KR: a normal empty result
        ({"results": {"KR": {"buy": [{"provider_id": 8}]}}}, 200),  # no flatrate key
        ({"results": {"KR": {"flatrate": None}}}, 200),
        ({"results": {"KR": []}}, 502),
        ({"results": {"KR": "x"}}, 502),
        ({"results": {"KR": {"flatrate": {"provider_id": 8}}}}, 502),
        ({"results": {"KR": {"flatrate": "8"}}}, 502),
        ({"results": {"KR": {"flatrate": [{"provider_id": 8}], "buy": {}}}}, 502),
        ({"results": []}, 502),
    ],
)
def test_watch_provider_shapes(client, fake_tmdb, kr, status):
    ott_catalog(fake_tmdb, {1: kr})
    for _ in range(2):
        res = client.get(url("my_ott"))
        assert res.status_code == status
    if status == 200:
        assert res.json()["state"] == "empty" and res.json()["total"] == 0
        assert fake_tmdb.count("/movie/1/watch/providers") == 1  # a valid answer is cached
    else:
        assert res.json()["error"]["code"] == "UPSTREAM_ERROR"
        assert fake_tmdb.count("/movie/1/watch/providers") == 2  # malformed: not cached


def test_one_malformed_title_is_a_partial_result(client, fake_tmdb):
    ott_catalog(fake_tmdb, {1: offers(flatrate=[8]), 2: {"results": {"KR": "x"}}})
    body = client.get(url("my_ott")).json()
    assert ids(body) == [1] and body["truncated"] is True and body["total"] is None


def ott_pages(fake, total_results: int) -> None:
    """20 titles per discover page; only the first title of each page is on netflix."""
    fake.route(
        "/discover/movie",
        lambda p: tmdb_page(
            [tmdb_movie(int(p["page"]) * 100 + i) for i in range(20)], int(p["page"]), total_results
        ),  # fmt: skip
    )
    for n in range(1, 6):
        for i in range(20):
            kr = offers(flatrate=[8]) if i == 0 else offers(buy=[8])
            fake.route(f"/movie/{n * 100 + i}/watch/providers", kr)


def test_my_ott_scan_limit_versus_page_filled_early(client, fake_tmdb):
    ott_pages(fake_tmdb, total_results=180)  # 9 upstream pages
    capped = client.get(url("my_ott", "page_size=4")).json()  # needs 5: met on page 5 exactly
    assert ids(capped) == [100, 200, 300, 400] and capped["has_next"] is True
    assert capped["truncated"] is True  # limit reached with pages 6-9 never scanned
    assert (capped["total"], capped["total_pages"]) == (None, None)
    assert fake_tmdb.count("/discover/movie") == 5
    early = client.get(url("my_ott", "page_size=1")).json()  # needs 2: met on page 2
    assert ids(early) == [100] and early["has_next"] is True
    assert early["truncated"] is False and early["total"] is None


def test_my_ott_fifth_page_being_the_last_is_complete(client, fake_tmdb):
    ott_pages(fake_tmdb, total_results=100)  # exactly 5 upstream pages
    body = client.get(url("my_ott", "page_size=4")).json()
    assert ids(body) == [100, 200, 300, 400] and body["has_next"] is True
    assert body["truncated"] is False and (body["total"], body["total_pages"]) == (5, 2)


# --- FGL-06-R2: provider_id types ----------------------------------------------------------


@pytest.mark.parametrize("kind", ["flatrate", "buy"])
@pytest.mark.parametrize(
    "offer",
    [{"provider_id": [8]}, {"provider_id": {"id": 8}}, {"provider_id": "8"},
     {"provider_id": True}, {"provider_id": False}, {"provider_id": 8.0},
     {"provider_id": 0}, {"provider_id": -8}, {"provider_id": None}, {}, "8", [8]],
)  # fmt: skip
def test_malformed_provider_ids_are_upstream_errors(client, fake_tmdb, kind, offer):
    ott_catalog(fake_tmdb, {1: {"results": {"KR": {kind: [offer]}}}})
    for _ in range(2):
        res = client.get(url("my_ott"))
        assert res.status_code == 502 and res.json()["error"]["code"] == "UPSTREAM_ERROR"
    assert fake_tmdb.count("/movie/1/watch/providers") == 2  # rejected before caching


def test_malformed_provider_id_on_one_title_is_partial(client, fake_tmdb):
    ott_catalog(fake_tmdb, {
        1: offers(flatrate=[8]),
        2: {"results": {"KR": {"flatrate": [{"provider_id": [8]}]}}},
    })  # fmt: skip
    body = client.get(url("my_ott")).json()
    assert ids(body) == [1] and body["truncated"] is True and body["total"] is None


def test_my_ott_search_with_malformed_provider_id_is_502(client, fake_tmdb):
    ott_catalog(fake_tmdb, {1: {"results": {"KR": {"flatrate": [{"provider_id": "8"}]}}}})
    res = client.get("/api/movies?scope=my_ott")
    assert res.status_code == 502 and res.json()["error"]["code"] == "UPSTREAM_ERROR"
