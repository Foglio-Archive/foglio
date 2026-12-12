"""FGL-05: GET /api/movies, /api/movies/{id}, /api/movies/{id}/similar."""

import json
import uuid

import pytest
from sqlalchemy import select, update

from app.core import clock as clock_module
from app.core.db import SessionLocal
from app.models import Movie, Provider, User, UserMovieRecord
from tests.conftest import (
    new_client,
    onboarded_client,
    register,
    tmdb_movie,
    tmdb_page,
)

SUMMARY_KEYS = {
    "id", "title", "original_title", "release_date", "release_year", "poster_url",
    "backdrop_url", "genre_ids", "rating", "vote_count", "popularity", "watched",
    "bookmarked", "personal_rating",
}  # fmt: skip
DETAIL_KEYS = SUMMARY_KEYS | {
    "overview", "runtime_minutes", "genres", "kr_release_date", "certification",
    "directors", "cast", "providers", "providers_status", "trailer", "trailer_status",
    "release_status",
}  # fmt: skip
PAGE_KEYS = {"items", "page", "page_size", "total", "total_pages", "has_next", "truncated"}


@pytest.fixture
def client(mail, fake_tmdb):
    return onboarded_client(mail, providers=("netflix", "wavve"))


@pytest.fixture
def verified_netflix():
    """Pretend netflix was verified as TMDB provider 8 (restored afterwards)."""
    with SessionLocal() as db:
        row = db.get(Provider, "netflix")
        saved = (row.tmdb_provider_ids_json, row.logo_path, row.available_for_filter)
        db.execute(
            update(Provider)
            .where(Provider.code == "netflix")
            .values(tmdb_provider_ids_json="[8]", available_for_filter=1)
        )
        db.commit()
    yield
    with SessionLocal() as db:
        db.execute(
            update(Provider)
            .where(Provider.code == "netflix")
            .values(
                tmdb_provider_ids_json=saved[0], logo_path=saved[1], available_for_filter=saved[2]
            )
        )
        db.commit()


def user_id(client) -> str:
    return client.get("/api/me").json()["id"]


def add_record(uid: str, movie_id: int, status: str, rating_half: int | None = None) -> None:
    now = clock_module.to_db(clock_module.now())
    with SessionLocal() as db:
        if db.get(Movie, movie_id) is None:
            db.add(
                Movie(
                    id=movie_id,
                    title="x",
                    original_title="x",
                    vote_count=0,
                    metadata_updated_at=now,
                )
            )
            db.flush()
        watched = status == "watched"
        number = (db.get(User, uid).next_ticket_no or 1) if watched else None
        db.add(
            UserMovieRecord(
                user_id=uid,
                movie_id=movie_id,
                status=status,
                bookmarked_at=None if watched else now,
                ticket_id=str(uuid.uuid4()) if watched else None,
                ticket_number=number,
                watched_at=now if watched else None,
                watched_date=now[:10] if watched else None,
                rating_half=rating_half,
                updated_at=now,
            )
        )
        if watched:
            db.execute(update(User).where(User.id == uid).values(next_ticket_no=number + 1))
        db.commit()


# --- access ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path", ["/api/movies", "/api/movies/1", "/api/movies/1/similar", "/api/people/1",
             "/api/people/1/movies"]
)  # fmt: skip
def test_requires_login_and_onboarding(mail, fake_tmdb, path):
    res = new_client().get(path)
    assert res.status_code == 401 and res.json()["error"]["code"] == "AUTH_REQUIRED"
    pending = new_client()
    register(pending, mail)
    res = pending.get(path)
    assert res.status_code == 409 and res.json()["error"]["code"] == "ONBOARDING_REQUIRED"
    assert fake_tmdb.calls == []


def test_catalog_still_open_before_onboarding(mail, fake_tmdb):
    pending = new_client()
    register(pending, mail)
    assert pending.get("/api/catalog/genres").status_code == 200
    assert pending.get("/api/catalog/providers").status_code == 200


# --- search: discover path -----------------------------------------------------------------


def test_default_list_uses_discover_popularity(client, fake_tmdb):
    fake_tmdb.route("/discover/movie", tmdb_page([tmdb_movie(157336)]))
    res = client.get("/api/movies")
    assert res.status_code == 200 and set(res.json()) == PAGE_KEYS | {"matched_person"}
    assert res.json()["matched_person"] is None
    assert res.headers["Cache-Control"] == "no-store"
    item = res.json()["items"][0]
    assert set(item) == SUMMARY_KEYS
    assert item["rating"] == 4.3 and item["release_year"] == 2014
    assert item["poster_url"] == "https://image.tmdb.org/t/p/w342/p157336.jpg"
    assert item["backdrop_url"] == "https://image.tmdb.org/t/p/w780/b157336.jpg"
    params = fake_tmdb.params("/discover/movie")[0]
    assert params["sort_by"] == "popularity.desc" and params["include_adult"] == "false"
    assert params["language"] == "ko-KR" and params["region"] == "KR"


@pytest.mark.parametrize(
    ("sort", "sort_by"),
    [
        ("popular", "popularity.desc"),
        ("rating", "vote_average.desc"),
        ("release_desc", "primary_release_date.desc"),
        ("release_asc", "primary_release_date.asc"),
    ],
)
def test_discover_sort(client, fake_tmdb, sort, sort_by):
    fake_tmdb.route("/discover/movie", tmdb_page([]))
    assert client.get(f"/api/movies?sort={sort}").status_code == 200
    params = fake_tmdb.params("/discover/movie")[0]
    assert params["sort_by"] == sort_by
    assert params.get("vote_count.gte") == ("20" if sort == "rating" else None)


def test_genre_filter_is_or(client, fake_tmdb):
    fake_tmdb.route("/discover/movie", tmdb_page([]))
    client.get("/api/movies?genre_ids=18,878")
    assert fake_tmdb.params("/discover/movie")[0]["with_genres"] == "18|878"


@pytest.mark.parametrize("page_size", [1, 20, 50])
def test_page_sizes_map_onto_tmdb_pages(client, fake_tmdb, page_size):
    def page(params):
        n = int(params["page"])
        return tmdb_page([tmdb_movie(n * 100 + i) for i in range(20)], n, total_results=95)

    fake_tmdb.route("/discover/movie", page)
    body = client.get(f"/api/movies?page=2&page_size={page_size}").json()
    expected = [100 * (i // 20 + 1) + i % 20 for i in range(page_size, 2 * page_size)]
    assert [m["id"] for m in body["items"]] == [e for e in expected if e < 600][:page_size]
    assert body["total"] == 95 and body["total_pages"] == -(-95 // page_size)
    assert body["has_next"] is (2 * page_size < 95) and body["truncated"] is False


def test_empty_result(client, fake_tmdb):
    fake_tmdb.route("/discover/movie", tmdb_page([]))
    body = client.get("/api/movies?genre_ids=99").json()
    assert body["items"] == [] and body["total"] == 0 and body["has_next"] is False


def test_unreachable_totals_are_not_claimed(client, fake_tmdb):
    def page(params):  # FGL-06-R1: one distinct movie per page (identical pages now dedupe)
        n = int(params["page"])
        return tmdb_page([tmdb_movie(n)], n, total_results=250_000)

    fake_tmdb.route("/discover/movie", page)
    body = client.get("/api/movies").json()
    assert body["truncated"] is True and body["total"] is None and body["total_pages"] is None
    assert body["has_next"] is True


@pytest.mark.parametrize(
    ("query", "status", "code"),
    [
        ("genre_ids=abc", 422, "VALIDATION_ERROR"),
        ("genre_ids=18,18", 422, "VALIDATION_ERROR"),
        ("genre_ids=" + ",".join(["18"] * 20), 422, "VALIDATION_ERROR"),
        ("genre_ids=999", 400, "INVALID_QUERY"),
        ("sort=newest", 422, "VALIDATION_ERROR"),
        ("scope=friends", 422, "VALIDATION_ERROR"),
        ("page=0", 422, "VALIDATION_ERROR"),
        ("page_size=51", 422, "VALIDATION_ERROR"),
        ("q=" + "가" * 101, 422, "VALIDATION_ERROR"),
        ("provider_codes=netflix", 400, "INVALID_QUERY"),  # scope=all, not filterable here
        ("provider_codes=bogus", 400, "INVALID_QUERY"),  # scope=all, unknown code
        ("scope=my_ott&provider_codes=tving", 400, "INVALID_QUERY"),  # not subscribed
        ("scope=my_ott&provider_codes=bogus", 400, "INVALID_QUERY"),
    ],
)
def test_invalid_filters(client, fake_tmdb, query, status, code):
    res = client.get(f"/api/movies?{query}")
    assert res.status_code == status and res.json()["error"]["code"] == code
    assert fake_tmdb.count("/discover/movie") == fake_tmdb.count("/search/movie") == 0


@pytest.mark.parametrize("path", ["/api/movies/0", "/api/movies/abc", "/api/movies/-1"])
def test_invalid_movie_id(client, path):
    assert client.get(path).status_code == 422


# --- search: my OTT -------------------------------------------------------------------------


def test_my_ott_without_verified_mapping_is_empty(client, fake_tmdb):
    body = client.get("/api/movies?scope=my_ott").json()
    assert body["items"] == [] and body["total"] == 0 and body["truncated"] is False
    assert fake_tmdb.count("/discover/movie") == 0  # never guesses provider ids


def test_my_ott_without_subscriptions_is_empty(mail, fake_tmdb, verified_netflix):
    client = onboarded_client(mail, providers=())
    assert client.get("/api/movies?scope=my_ott").json()["items"] == []
    assert fake_tmdb.count("/discover/movie") == 0


def flatrate_on(*provider_ids):
    return {"results": {"KR": {"flatrate": [{"provider_id": i} for i in provider_ids]}}}


def test_my_ott_discover_uses_flatrate_kr_or(client, fake_tmdb, verified_netflix):
    fake_tmdb.route("/discover/movie", tmdb_page([tmdb_movie(1)]))
    fake_tmdb.route("/movie/1/watch/providers", flatrate_on(8))
    for query in ("scope=my_ott", "scope=my_ott&provider_codes=netflix"):
        body = client.get(f"/api/movies?{query}").json()
        assert [m["id"] for m in body["items"]] == [1]
        assert body["total"] == 1 and body["truncated"] is False
    for params in fake_tmdb.params("/discover/movie"):
        assert params["with_watch_providers"] == "8"
        assert params["watch_region"] == "KR"
        assert params["with_watch_monetization_types"] == "flatrate"


def test_all_scope_filters_any_filterable_ott(mail, fake_tmdb, verified_netflix):
    """FGL-16-B: scope=all accepts any filterable OTT, subscribed or not."""
    client = onboarded_client(mail, providers=())
    fake_tmdb.route("/discover/movie", tmdb_page([tmdb_movie(1), tmdb_movie(2)]))
    fake_tmdb.route("/movie/1/watch/providers", flatrate_on(8))
    fake_tmdb.route("/movie/2/watch/providers", flatrate_on(356))
    body = client.get("/api/movies?scope=all&provider_codes=netflix").json()
    assert [m["id"] for m in body["items"]] == [1]  # still checked per title
    params = fake_tmdb.params("/discover/movie")[0]
    assert params["with_watch_providers"] == "8" and params["watch_region"] == "KR"
    assert client.get("/api/movies?scope=my_ott&provider_codes=netflix").status_code == 400


def test_my_ott_checks_flatrate_per_title(client, fake_tmdb, verified_netflix):
    """Real TMDB (2026-12-10): discover 'provider X + flatrate' also returned titles that X
    only sells (flatrate came from another provider). Each title is re-checked."""
    fake_tmdb.route(
        "/discover/movie",
        lambda params: tmdb_page([tmdb_movie(i) for i in (1, 2, 3)], total_results=3),
    )
    fake_tmdb.route("/movie/1/watch/providers", flatrate_on(8))
    fake_tmdb.route(  # flatrate elsewhere, only buy on Netflix
        "/movie/2/watch/providers",
        {"results": {"KR": {"flatrate": [{"provider_id": 356}], "buy": [{"provider_id": 8}]}}},
    )
    fake_tmdb.route("/movie/3/watch/providers", flatrate_on(8, 356))
    body = client.get("/api/movies?scope=my_ott&sort=popular").json()
    assert [m["id"] for m in body["items"]] == [3, 1] and body["total"] == 2


def test_my_ott_scans_at_most_five_pages(client, fake_tmdb, verified_netflix):
    def page(params):
        n = int(params["page"])
        return tmdb_page([tmdb_movie(n * 100 + i) for i in range(20)], n, total_results=400)

    fake_tmdb.route("/discover/movie", page)
    for n in range(1, 6):
        for i in range(20):
            fake_tmdb.route(f"/movie/{n * 100 + i}/watch/providers", flatrate_on(8))
    body = client.get("/api/movies?scope=my_ott&page_size=50&page=2").json()
    assert fake_tmdb.count("/discover/movie") == 5
    assert body["truncated"] is True and body["total"] is None and len(body["items"]) == 50
    assert body["has_next"] is False  # 100 candidates = 2 pages of 50


# --- search: title + post-processing --------------------------------------------------------


def test_title_search_is_honest_about_the_scan_limit(client, fake_tmdb):
    def page(params):
        n = int(params["page"])
        return {"page": n, "total_pages": 9, "total_results": 180,
                "results": [tmdb_movie(n * 100 + i) for i in range(20)]}  # fmt: skip

    fake_tmdb.route("/search/movie", page)
    body = client.get("/api/movies?q=  star  &page_size=50").json()
    assert fake_tmdb.count("/search/movie") == 5  # never more than 5 upstream pages
    assert body["truncated"] is True and body["total"] is None and body["total_pages"] is None
    assert body["has_next"] is True and len(body["items"]) == 50
    assert fake_tmdb.params("/search/movie")[0]["query"] == "star"  # trimmed
    # Page 2 comes from the cached candidate list: no new upstream calls, no duplicates.
    second = client.get("/api/movies?q=star&page=2&page_size=50").json()
    assert fake_tmdb.count("/search/movie") == 5
    ids = [m["id"] for m in body["items"]] + [m["id"] for m in second["items"]]
    assert len(ids) == len(set(ids)) == 100
    assert client.get("/api/movies?q=star&page=3&page_size=50").json()["items"] == []


def test_title_search_with_genre_and_sort_post_processing(client, fake_tmdb):
    movies = [
        tmdb_movie(1, genre_ids=[18], release_date="2001-01-01", vote_average=6.0),
        tmdb_movie(2, genre_ids=[35], release_date="2010-01-01"),
        tmdb_movie(3, genre_ids=[878], release_date="", vote_average=9.9),
        tmdb_movie(4, genre_ids=[18, 878], release_date="2020-01-01", vote_count=5),
        tmdb_movie(5, genre_ids=[878], release_date="2020-01-01", vote_average=7.0),
    ]
    fake_tmdb.route("/search/movie", {"page": 1, "total_pages": 1, "results": movies})
    body = client.get("/api/movies?q=x&genre_ids=18,878&sort=release_desc").json()
    assert [m["id"] for m in body["items"]] == [4, 5, 1, 3]  # tie by id, undated last
    assert body["total"] == 4 and body["truncated"] is False
    rating = client.get("/api/movies?q=x&genre_ids=18,878&sort=rating").json()
    assert [m["id"] for m in rating["items"]] == [3, 5, 1, 4]  # < 20 votes last


# --- search: actor / director name (FGL-16-B) -----------------------------------------------


def tom_cruise(fake, name="톰 크루즈", original_name="Tom Cruise"):
    fake.route("/search/person", tmdb_page([
        {"id": 500, "name": name, "original_name": original_name},
        {"id": 501, "name": "톰 크루즈 주니어"}]))  # fmt: skip
    fake.route("/person/500/movie_credits", {
        "cast": [tmdb_movie(1, popularity=5.0, genre_ids=[28], character="Ethan"),
                 tmdb_movie(2, popularity=9.0, genre_ids=[18], character="Maverick"),
                 tmdb_movie(3, adult=True, character="x")],
        "crew": [tmdb_movie(4, popularity=7.0, genre_ids=[28], job="Director"),
                 tmdb_movie(5, popularity=8.0, job="Producer")]})  # fmt: skip


def ids_of(body) -> list[int]:
    return [m["id"] for m in body["items"]]


@pytest.mark.parametrize("q", ["톰 크루즈", "톰크루즈", " 톰  크루즈 ", "tomcruise", "TOM CRUISE"])
def test_person_name_lists_their_movies_first(client, fake_tmdb, q):
    tom_cruise(fake_tmdb)
    titles = [tmdb_movie(2, popularity=9.0), tmdb_movie(90, popularity=50.0)]
    fake_tmdb.route("/search/movie", tmdb_page(titles))
    body = client.get("/api/movies", params={"q": q}).json()
    # acted/directed by popularity (producer and adult left out), then new title hits only
    assert ids_of(body) == [2, 4, 1, 90] and body["total"] == 4
    assert body["matched_person"] == {"id": 500, "name": "톰 크루즈"}
    assert fake_tmdb.params("/search/person")[0]["query"] == q.strip()


def test_title_search_is_unchanged_when_the_top_person_differs(client, fake_tmdb):
    fake_tmdb.route("/search/person", tmdb_page([{"id": 7, "name": "기생충 연구가"}]))
    fake_tmdb.route("/search/movie", tmdb_page([tmdb_movie(496243)]))
    body = client.get("/api/movies?q=기생충").json()
    assert ids_of(body) == [496243] and body["matched_person"] is None
    assert fake_tmdb.count("/person/7/movie_credits") == 0
    fake_tmdb.route("/search/person", tmdb_page([]))
    body = client.get("/api/movies?q=인터스텔라").json()
    assert body["matched_person"] is None


def test_person_search_applies_genre_sort_and_paging(client, fake_tmdb):
    tom_cruise(fake_tmdb)
    fake_tmdb.route("/search/movie", tmdb_page([tmdb_movie(90, genre_ids=[28]),
                                                tmdb_movie(91, genre_ids=[18])]))  # fmt: skip
    body = client.get("/api/movies?q=톰 크루즈&genre_ids=28").json()
    assert ids_of(body) == [4, 1, 90]  # drama 2 and 91 filtered on both sides
    first = client.get("/api/movies?q=톰 크루즈&page_size=2").json()
    second = client.get("/api/movies?q=톰 크루즈&page_size=2&page=2").json()
    assert ids_of(first) == [2, 4] and first["has_next"] is True
    assert ids_of(second) == [1, 91] and second["has_next"] is True
    assert second["matched_person"] == {"id": 500, "name": "톰 크루즈"}


def test_person_search_checks_ott_per_title(client, fake_tmdb, verified_netflix):
    tom_cruise(fake_tmdb)
    fake_tmdb.route("/search/movie", tmdb_page([tmdb_movie(90)]))
    for movie_id, offer in ((1, flatrate_on(8)), (2, flatrate_on(356)), (4, flatrate_on(8)),
                            (90, flatrate_on(8))):  # fmt: skip
        fake_tmdb.route(f"/movie/{movie_id}/watch/providers", offer)
    body = client.get("/api/movies?q=톰크루즈&scope=my_ott&provider_codes=netflix").json()
    assert ids_of(body) == [4, 1, 90] and body["truncated"] is False


@pytest.mark.parametrize("broken", ["/search/person", "/person/500/movie_credits"])
def test_person_lookup_failure_falls_back_to_title_search(client, fake_tmdb, broken):
    tom_cruise(fake_tmdb)
    fake_tmdb.route(broken, (500, {}))
    fake_tmdb.route("/search/movie", tmdb_page([tmdb_movie(90)]))
    res = client.get("/api/movies?q=톰 크루즈")
    assert res.status_code == 200
    assert ids_of(res.json()) == [90] and res.json()["matched_person"] is None


def test_matched_person_uses_original_name_when_name_is_missing(client, fake_tmdb):
    tom_cruise(fake_tmdb, name=None)
    fake_tmdb.route("/search/movie", tmdb_page([]))
    body = client.get("/api/movies?q=Tom Cruise").json()
    assert body["matched_person"] == {"id": 500, "name": "Tom Cruise"}
    assert ids_of(body) == [2, 4, 1]


def test_title_search_with_my_ott_checks_each_candidate(client, fake_tmdb, verified_netflix):
    fake_tmdb.route(
        "/search/movie",
        {"page": 1, "total_pages": 1, "results": [tmdb_movie(i) for i in (1, 2, 3)]},
    )
    netflix = {"results": {"KR": {"flatrate": [{"provider_id": 8, "provider_name": "Netflix"}]}}}
    fake_tmdb.route("/movie/1/watch/providers", netflix)
    fake_tmdb.route("/movie/2/watch/providers", {"results": {"KR": {"rent": [{"provider_id": 8}]}}})
    fake_tmdb.route("/movie/3/watch/providers", (503, {}))
    body = client.get("/api/movies?q=x&scope=my_ott").json()
    assert [m["id"] for m in body["items"]] == [1]  # rent is not flatrate
    assert body["truncated"] is True and body["total"] is None  # movie 3 is unknown


def test_my_ott_all_checks_failing_is_an_outage_not_empty(client, fake_tmdb, verified_netflix):
    fake_tmdb.route("/discover/movie", tmdb_page([tmdb_movie(i) for i in (1, 2)], total_results=2))
    fake_tmdb.route("/movie/1/watch/providers", (503, {}))
    fake_tmdb.route("/movie/2/watch/providers", (503, {}))
    response = client.get("/api/movies?scope=my_ott")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    fake_tmdb.route("/movie/1/watch/providers", (200, "not json"))
    fake_tmdb.route("/movie/2/watch/providers", (200, "not json"))
    assert client.get("/api/movies?scope=my_ott").status_code == 502


def test_my_ott_partial_failure_is_not_cached(client, fake_tmdb, verified_netflix):
    fake_tmdb.route("/discover/movie", tmdb_page([tmdb_movie(i) for i in (1, 2)], total_results=2))
    fake_tmdb.route("/movie/1/watch/providers", flatrate_on(8))
    fake_tmdb.route(
        "/movie/2/watch/providers", *[(503, {})] * 3, flatrate_on(8)
    )  # 3 = try + 2 retries
    first = client.get("/api/movies?scope=my_ott").json()
    assert [m["id"] for m in first["items"]] == [1]
    assert first["truncated"] is True and first["total"] is None
    second = client.get("/api/movies?scope=my_ott").json()  # recovered: rechecked, not cached
    assert sorted(m["id"] for m in second["items"]) == [1, 2]
    assert second["truncated"] is False and second["total"] == 2
    discover_calls = fake_tmdb.count("/discover/movie")
    assert client.get("/api/movies?scope=my_ott").json() == second  # complete result is cached
    assert fake_tmdb.count("/discover/movie") == discover_calls


def test_my_ott_verified_but_none_available_is_normal_empty(client, fake_tmdb, verified_netflix):
    fake_tmdb.route("/discover/movie", tmdb_page([tmdb_movie(1)], total_results=1))
    fake_tmdb.route("/movie/1/watch/providers", {"results": {"KR": {"buy": [{"provider_id": 8}]}}})
    response = client.get("/api/movies?scope=my_ott")
    assert response.status_code == 200
    assert response.json() | {"items": None} == {
        "items": None, "page": 1, "page_size": 20, "total": 0, "total_pages": 0,
        "has_next": False, "truncated": False, "matched_person": None,
    }  # fmt: skip


def test_adult_and_malformed_items(client, fake_tmdb):
    fake_tmdb.route(
        "/search/movie",
        {"page": 1, "total_pages": 1,
         "results": [tmdb_movie(1, adult=True), tmdb_movie(2, poster_path="http://evil/x.jpg",
                                                           backdrop_path=None, vote_count=0)]},
    )  # fmt: skip
    item = client.get("/api/movies?q=x").json()["items"]
    assert [m["id"] for m in item] == [2]
    assert item[0]["poster_url"] is None and item[0]["backdrop_url"] is None
    assert item[0]["rating"] is None  # no votes
    fake_tmdb.route("/search/movie", {"page": 1, "total_pages": 1, "results": [{"title": "no id"}]})
    res = client.get("/api/movies?q=y")
    assert res.status_code == 502 and res.json()["error"]["code"] == "UPSTREAM_ERROR"
    fake_tmdb.route("/discover/movie", {"page": 1})
    assert client.get("/api/movies").status_code == 502


# --- detail ---------------------------------------------------------------------------------


def credits(n_cast=12):
    return {
        "cast": [
            {"id": 1000 + i, "name": f"배우{i}", "original_name": f"Actor {i}",
             "profile_path": f"/a{i}.jpg", "order": n_cast - 1 - i, "character": "c"}
            for i in range(n_cast)
        ],
        "crew": [
            {"id": 500, "name": "감독", "original_name": "Director", "job": "Director"},
            {"id": 500, "name": "감독", "original_name": "Director", "job": "Director"},
            {"id": 501, "name": "작가", "job": "Writer"},
        ],
    }  # fmt: skip


def movie_detail(movie_id=157336, **over):
    defaults = {
        "genres": [{"id": 878, "name": "SF"}, {"id": 18, "name": "드라마"}],
        "overview": "우주",
        "runtime": 169,
        "credits": credits(),
        "genre_ids": None,  # /movie/{id} has genres, not genre_ids
    }
    return tmdb_movie(movie_id, **(defaults | over))


def kr_release(*entries):
    return {"results": [{"iso_3166_1": "US", "release_dates": [{"type": 3, "certification": "PG-13",
            "release_date": "2014-11-07T00:00:00.000Z"}]},
            {"iso_3166_1": "KR", "release_dates": list(entries)}]}  # fmt: skip


def rd(type_, date="2014-11-06T00:00:00.000Z", cert=""):
    return {"type": type_, "release_date": date, "certification": cert}


def setup_detail(fake, movie_id=157336, **routes):
    fake.route(f"/movie/{movie_id}", routes.get("base", movie_detail(movie_id)))
    fake.route(
        f"/movie/{movie_id}/release_dates",
        routes.get("release", kr_release(rd(3, cert="12"), rd(3, "2014-11-05T00:00:00.000Z"))),
    )
    fake.route(
        f"/movie/{movie_id}/watch/providers",
        routes.get("providers", {"results": {"KR": {}}}),
    )
    fake.route(f"/movie/{movie_id}/videos", routes.get("videos", {"results": []}))


def test_detail_dto(client, fake_tmdb):
    setup_detail(fake_tmdb)
    res = client.get("/api/movies/157336")
    body = res.json()
    assert res.status_code == 200 and set(body) == DETAIL_KEYS
    assert body["rating"] == 4.3 and body["runtime_minutes"] == 169
    assert body["genre_ids"] == [878, 18] and body["genres"][0] == {"id": 878, "name": "SF"}
    assert body["kr_release_date"] == "2014-11-05" and body["certification"] == "12"
    assert body["release_status"] == "available"
    assert [d["id"] for d in body["directors"]] == [500]  # deduped, Writer excluded
    assert body["directors"][0]["roles"] == ["director"]
    assert len(body["cast"]) == 10 and [c["id"] for c in body["cast"]][:2] == [1011, 1010]
    assert body["cast"][0]["profile_url"] == "https://image.tmdb.org/t/p/w185/a11.jpg"
    assert body["providers"] == [] and body["providers_status"] == "empty"
    assert body["trailer"] is None and body["trailer_status"] == "empty"
    params = fake_tmdb.params("/movie/157336")[0]
    assert params["append_to_response"] == "credits" and params["language"] == "ko-KR"


@pytest.mark.parametrize(
    ("vote_average", "vote_count", "rating"),
    [(8.6, 10, 4.3), (8.65, 10, 4.3), (8.7, 1, 4.4), (10, 3, 5.0), (0, 0, None), (7.0, 0, None)],
)
def test_rating_conversion(client, fake_tmdb, vote_average, vote_count, rating):
    setup_detail(fake_tmdb, base=movie_detail(vote_average=vote_average, vote_count=vote_count))
    assert client.get("/api/movies/157336").json()["rating"] == rating


@pytest.mark.parametrize(
    ("entries", "date", "cert", "status"),
    [
        ([rd(2, cert="15")], None, "15", "available"),  # limited only: no KR theatrical date
        ([rd(3, cert="12"), rd(4, cert="15")], "2014-11-06", "12", "available"),
        ([rd(2, cert="12"), rd(4, cert="15")], None, "12", "available"),
        ([rd(4, cert="12"), rd(5, cert="15")], None, None, "empty"),  # conflicting: no guess
        ([rd(3, "not-a-date")], None, None, "empty"),
        ([], None, None, "empty"),
    ],
)
def test_kr_release_and_certification(client, fake_tmdb, entries, date, cert, status):
    setup_detail(fake_tmdb, release=kr_release(*entries))
    body = client.get("/api/movies/157336").json()
    assert (body["kr_release_date"], body["certification"], body["release_status"]) == (
        date,
        cert,
        status,
    )


def test_missing_images_are_null(client, fake_tmdb):
    base = movie_detail(poster_path=None, backdrop_path="../../etc/passwd")
    base["credits"]["cast"][11]["profile_path"] = None  # order 0: first billed
    setup_detail(fake_tmdb, base=base)
    body = client.get("/api/movies/157336").json()
    assert body["poster_url"] is None and body["backdrop_url"] is None
    assert body["cast"][0]["profile_url"] is None


def test_providers_merged_by_id_with_types(client, fake_tmdb, verified_netflix):
    kr = {
        "flatrate": [{"provider_id": 8, "provider_name": "Netflix", "logo_path": "/n.png",
                      "display_priority": 1}],
        "rent": [{"provider_id": 8, "provider_name": "Netflix", "display_priority": 1},
                 {"provider_id": 3, "provider_name": "Google Play Movies", "display_priority": 5}],
        "buy": [{"provider_id": 3, "provider_name": "Google Play Movies", "display_priority": 5}],
        "free": [{"provider_id": 999, "provider_name": "Free TV", "display_priority": 9}],
        "ads": [{"provider_id": 999, "provider_name": "Free TV", "display_priority": 9}],
    }  # fmt: skip
    setup_detail(fake_tmdb, providers={"results": {"KR": kr, "US": {"flatrate": []}}})
    body = client.get("/api/movies/157336").json()
    assert body["providers_status"] == "available"
    rows = [(p["provider_id"], p["code"], p["types"], p["subscribed"]) for p in body["providers"]]
    assert rows == [
        (8, "netflix", ["flatrate", "rent"], True),
        (3, None, ["rent", "buy"], False),  # not one of the 8 settings OTTs
        (999, None, ["free", "ads"], False),
    ]  # fmt: skip
    assert body["providers"][0]["logo_url"] == "https://image.tmdb.org/t/p/w92/n.png"


def test_netflix_ad_tier_is_hidden(client, fake_tmdb, verified_netflix):
    kr = {
        "flatrate": [
            {
                "provider_id": 1796,
                "provider_name": "Netflix Standard with Ads",
                "display_priority": 0,
            },
            {"provider_id": 8, "provider_name": "Netflix", "display_priority": 1},
        ]
    }
    setup_detail(fake_tmdb, providers={"results": {"KR": kr}})
    body = client.get("/api/movies/157336").json()
    assert [p["provider_id"] for p in body["providers"]] == [8]


def test_unverified_mapping_never_subscribed(client, fake_tmdb):
    kr = {"flatrate": [{"provider_id": 8, "provider_name": "Netflix"}]}
    setup_detail(fake_tmdb, providers={"results": {"KR": kr}})
    provider = client.get("/api/movies/157336").json()["providers"][0]
    assert provider["code"] is None and provider["subscribed"] is False


def test_no_kr_providers_is_empty_not_error(client, fake_tmdb):
    setup_detail(fake_tmdb, providers={"results": {"US": {"flatrate": [{"provider_id": 8}]}}})
    assert client.get("/api/movies/157336").json()["providers_status"] == "empty"


def test_extra_failures_keep_the_detail(client, fake_tmdb):
    setup_detail(fake_tmdb, release=(503, {}), providers=(500, {}), videos={"results": "bad"})
    res = client.get("/api/movies/157336")
    body = res.json()
    assert res.status_code == 200 and body["title"] == "영화 157336"
    assert (
        body["providers_status"]
        == body["trailer_status"]
        == body["release_status"]
        == ("unavailable")
    )
    assert body["providers"] == [] and body["trailer"] is None
    assert body["kr_release_date"] is None and body["certification"] is None


def video(key, lang="ko", official=True, site="YouTube", type_="Trailer"):
    return {"key": key, "iso_639_1": lang, "official": official, "site": site, "type": type_}


@pytest.mark.parametrize(
    ("videos", "expected"),
    [
        ([video("enOfficial1", "en"), video("koUnofficia", "ko", False)], "enOfficial1"),
        ([video("enOfficial1", "en"), video("koOfficial1", "ko")], "koOfficial1"),
        ([video("koUnofficia", "ko", False), video("enUnofficia", "en", False)], "koUnofficia"),
        ([video("teaserKey01", type_="Teaser"), video("vimeoKey001", site="Vimeo")], None),
        ([video("bad key!"), video("jaOfficial1", "ja")], None),
    ],
)
def test_trailer_priority(client, fake_tmdb, videos, expected):
    setup_detail(fake_tmdb, videos={"results": videos})
    body = client.get("/api/movies/157336").json()
    assert (body["trailer"] or {}).get("key") == expected
    assert body["trailer_status"] == ("available" if expected else "empty")
    if expected:
        assert set(body["trailer"]) == {"site", "key", "language", "official"}
    params = fake_tmdb.params("/movie/157336/videos")[0]
    assert params["include_video_language"] == "ko,en"


@pytest.mark.parametrize(
    ("base", "status", "code"),
    [
        ((404, {"status_code": 34}), 404, "NOT_FOUND"),
        ((503, {}), 503, "UPSTREAM_UNAVAILABLE"),
        ({"id": 157336, "title": "no credits"}, 502, "UPSTREAM_ERROR"),
        ({"id": 1, "credits": {"cast": [], "crew": []}}, 502, "UPSTREAM_ERROR"),  # wrong id
    ],
)
def test_detail_base_failures(client, fake_tmdb, base, status, code):
    setup_detail(fake_tmdb, base=base)
    res = client.get("/api/movies/157336")
    assert res.status_code == status and res.json()["error"]["code"] == code


def test_adult_detail_is_not_found(client, fake_tmdb):
    setup_detail(fake_tmdb, base=movie_detail(adult=True))
    assert client.get("/api/movies/157336").status_code == 404


def test_similar(client, fake_tmdb):
    fake_tmdb.route("/movie/157336/similar", tmdb_page([tmdb_movie(2), tmdb_movie(3)]))
    body = client.get("/api/movies/157336/similar?page_size=1").json()
    assert set(body) == PAGE_KEYS and [m["id"] for m in body["items"]] == [2]
    assert body["total"] == 2 and body["has_next"] is True
    assert client.get("/api/movies/999/similar").status_code == 404


# --- personalisation and isolation ----------------------------------------------------------


def test_personal_fields_are_per_user(mail, fake_tmdb):
    alice = onboarded_client(mail)
    bob = onboarded_client(mail)
    add_record(user_id(alice), 9001, "watched", rating_half=9)
    add_record(user_id(bob), 9002, "bookmarked")
    fake_tmdb.route("/discover/movie", tmdb_page([tmdb_movie(9001), tmdb_movie(9002)]))
    setup_detail(fake_tmdb, movie_id=9001)

    def flags(client):
        items = client.get("/api/movies").json()["items"]
        return {m["id"]: (m["watched"], m["bookmarked"], m["personal_rating"]) for m in items}

    assert flags(alice) == {9001: (True, False, 4.5), 9002: (False, False, None)}
    assert flags(bob) == {9001: (False, False, None), 9002: (False, True, None)}
    # The detail is cached once and shared, yet personal fields never leak between users.
    assert alice.get("/api/movies/9001").json()["personal_rating"] == 4.5
    assert bob.get("/api/movies/9001").json()["watched"] is False
    assert fake_tmdb.count("/movie/9001") == 1


def test_personal_fields_query_once_for_a_page(client, fake_tmdb, monkeypatch):
    from app.services import movies

    calls = []
    real = movies.personal_fields
    monkeypatch.setattr(movies, "personal_fields", lambda *a: calls.append(1) or real(*a))
    fake_tmdb.route("/discover/movie", tmdb_page([tmdb_movie(i) for i in range(1, 21)]))
    client.get("/api/movies")
    assert calls == [1]


def test_read_apis_never_write(client, fake_tmdb):
    setup_detail(fake_tmdb, movie_id=777001)
    fake_tmdb.route("/discover/movie", tmdb_page([tmdb_movie(777002)]))
    client.get("/api/movies/777001")
    client.get("/api/movies")
    with SessionLocal() as db:
        assert db.scalars(select(Movie).where(Movie.id.in_([777001, 777002]))).all() == []
        assert (
            db.scalars(
                select(UserMovieRecord).where(UserMovieRecord.movie_id.in_([777001, 777002]))
            ).all()
            == []
        )


def test_openapi_lists_new_endpoints(client):
    paths = set(client.get("/openapi.json").json()["paths"])
    assert {
        "/api/movies", "/api/movies/{movie_id}", "/api/movies/{movie_id}/similar",
        "/api/people/{person_id}", "/api/people/{person_id}/movies",
    } <= paths  # fmt: skip


def test_provider_ids_json_unchanged_by_reads(client, fake_tmdb):
    with SessionLocal() as db:
        before = {p.code: p.tmdb_provider_ids_json for p in db.scalars(select(Provider))}
    setup_detail(fake_tmdb)
    client.get("/api/movies/157336")
    with SessionLocal() as db:
        after = {p.code: p.tmdb_provider_ids_json for p in db.scalars(select(Provider))}
    assert before == after and all(json.loads(v) == [] for v in after.values())


# --- FGL-06-R1: dedupe before paging, bounded lists, TMDB count validation -------------------


def boundary_duplicate_pages(fake, path: str) -> None:
    """TMDB page 2 repeats the last title of page 1 and lists 21 twice (38 unique titles)."""
    first = [tmdb_movie(i) for i in range(1, 21)]
    second = [tmdb_movie(i) for i in (20, 21, 21, *range(22, 39))]

    def page(params):
        n = int(params["page"])
        return tmdb_page(first if n == 1 else second, n, total_results=40)

    fake.route(path, page)


@pytest.mark.parametrize(
    ("path", "api"),
    [("/discover/movie", "/api/movies"), ("/movie/157336/similar", "/api/movies/157336/similar")],
)
@pytest.mark.parametrize("page_size", [7, 20])
def test_duplicates_across_tmdb_pages_never_repeat(client, fake_tmdb, path, api, page_size):
    boundary_duplicate_pages(fake_tmdb, path)
    seen, page = [], 1
    while True:
        body = client.get(f"{api}?page={page}&page_size={page_size}").json()
        seen += [m["id"] for m in body["items"]]
        if not body["has_next"]:
            break
        page += 1
    assert seen == list(range(1, 39))  # every title once, in TMDB order
    assert (body["total"], body["total_pages"]) == (38, -(-38 // page_size))  # all read: exact
    assert body["truncated"] is False


def test_dropped_titles_make_an_unread_total_unknown(client, fake_tmdb):
    def page(params):
        n = int(params["page"])
        movies = [tmdb_movie(n * 100 + i) for i in range(20)]
        if n == 1:
            movies[5] = tmdb_movie(100)  # repeated within the page
            movies[6] = tmdb_movie(106, adult=True)
        return tmdb_page(movies, n, total_results=60)

    fake_tmdb.route("/discover/movie", page)
    body = client.get("/api/movies?page_size=10").json()
    assert [m["id"] for m in body["items"]] == [100, 101, 102, 103, 104, 107, 108, 109, 110, 111]
    assert body["total"] is None and body["total_pages"] is None  # TMDB's 60 is no longer true
    assert body["has_next"] is True and body["truncated"] is False


def test_plain_lists_read_at_most_25_upstream_pages(client, fake_tmdb):
    def page(params):
        n = int(params["page"])
        return tmdb_page([tmdb_movie(n * 100 + i) for i in range(20)], n, total_results=20_000)

    fake_tmdb.route("/discover/movie", page)
    beyond = client.get("/api/movies?page=30&page_size=20").json()
    assert beyond["items"] == [] and beyond["has_next"] is False
    assert beyond["truncated"] is True and beyond["total"] is None
    assert max(int(p["page"]) for p in fake_tmdb.params("/discover/movie")) == 25
    last = client.get("/api/movies?page=25&page_size=20").json()
    assert [m["id"] for m in last["items"]][0] == 2500 and last["has_next"] is False
    assert fake_tmdb.count("/discover/movie") == 25  # the second request was all cache hits


@pytest.mark.parametrize("bad", ["5", -1, True, 2.5, None])
@pytest.mark.parametrize(
    ("api", "path"),
    [
        ("/api/movies", "/discover/movie"),
        ("/api/movies?q=x", "/search/movie"),
        ("/api/movies?scope=my_ott", "/discover/movie"),
        ("/api/movies/157336/similar", "/movie/157336/similar"),
    ],
)
def test_malformed_total_pages_is_an_upstream_error(
    client, fake_tmdb, verified_netflix, api, path, bad
):
    body = {"page": 1, "results": [tmdb_movie(1)], "total_results": 1}
    if bad is not None:
        body["total_pages"] = bad
    fake_tmdb.route(path, body)
    netflix = {"results": {"KR": {"flatrate": [{"provider_id": 8}]}}}
    fake_tmdb.route("/movie/1/watch/providers", netflix)
    for _ in range(2):
        res = client.get(api)
        assert res.status_code == 502 and res.json()["error"]["code"] == "UPSTREAM_ERROR"
    assert fake_tmdb.count(path) == 2  # the malformed page was not cached


# --- FGL-06-R2: has_next needs a real next title; provider_id types -------------------------


@pytest.mark.parametrize("rest", ["duplicates", "adult"])
def test_has_next_needs_a_real_next_unique_title(client, fake_tmdb, rest):
    first = [tmdb_movie(i) for i in range(1, 21)]
    if rest == "duplicates":
        second = [tmdb_movie(i) for i in range(1, 21)]
    else:
        second = [tmdb_movie(100 + i, adult=True) for i in range(20)]

    def page(params):
        n = int(params["page"])
        return tmdb_page(first if n == 1 else second, n, total_results=40)

    fake_tmdb.route("/discover/movie", page)
    body = client.get("/api/movies?page_size=20").json()
    assert [m["id"] for m in body["items"]] == list(range(1, 21))
    assert body["has_next"] is False  # page 2 holds nothing new
    assert (body["total"], body["total_pages"]) == (20, 1)  # everything read: exact
    assert client.get("/api/movies?page_size=19").json()["has_next"] is True


def test_has_next_reads_past_duplicate_pages_to_a_new_title(client, fake_tmdb):
    def page(params):
        n = int(params["page"])
        ids = range(1, 21) if n < 4 else range(21, 41)  # pages 2-3 repeat page 1
        return tmdb_page([tmdb_movie(i) for i in ids], n, total_results=80)

    fake_tmdb.route("/movie/157336/similar", page)
    body = client.get("/api/movies/157336/similar?page_size=20").json()
    assert body["has_next"] is True and body["total"] == 40  # read to the last page: exact
    assert fake_tmdb.count("/movie/157336/similar") == 4
    second = client.get("/api/movies/157336/similar?page=2&page_size=20").json()
    assert [m["id"] for m in second["items"]] == list(range(21, 41))
    assert second["has_next"] is False and second["total"] == 40


def test_has_next_stops_at_the_25_page_limit(client, fake_tmdb):
    def page(params):
        n = int(params["page"])
        return tmdb_page([tmdb_movie(i) for i in range(1, 21)], n, 2_000)  # all repeat page 1

    fake_tmdb.route("/discover/movie", page)
    body = client.get("/api/movies?page_size=20").json()
    assert body["has_next"] is False and body["truncated"] is True and body["total"] is None
    assert fake_tmdb.count("/discover/movie") == 25  # never past the limit


@pytest.mark.parametrize(
    "offer",
    [{"provider_id": [8]}, {"provider_id": {"id": 8}}, {"provider_id": "8"},
     {"provider_id": True}, {"provider_id": 8.0}, {"provider_id": 0}, {}, "8"],
)  # fmt: skip
def test_detail_with_malformed_provider_ids_marks_providers_unavailable(client, fake_tmdb, offer):
    setup_detail(fake_tmdb, providers={"results": {"KR": {"flatrate": [offer]}}})
    body = client.get("/api/movies/157336").json()
    assert body["providers_status"] == "unavailable" and body["providers"] == []
    client.get("/api/movies/157336")
    assert fake_tmdb.count("/movie/157336/watch/providers") == 2  # not cached
