"""FGL-06-B-R3: content quality policy A on recommendation lists; B/C lists unchanged."""

import pytest

from app.core.cache import cache
from app.services.movies import parse_movie
from app.services.quality import RECOMMENDATION_MIN_VOTES, contains_hangul, recommendable
from tests import test_home
from tests.conftest import tmdb_movie, tmdb_page
from tests.test_home import PAGE_KEYS, ids, kr_dates, offers, url
from tests.test_movies import add_record, user_id
from tests.test_records import bookmark, film, rate, watch, watched_ids, watchlist_ids

client, mapping = test_home.client, test_home.mapping  # shared fixtures

# --- 20: the shared check --------------------------------------------------------------------

BAD = {
    "foreign-overview": {"overview": "İki aile arasında kalan bir kadın."},
    "english-overview": {"overview": "A woman between two families."},
    "null-overview": {"overview": None},
    "blank-overview": {"overview": "   "},
    "number-overview": {"overview": 3},
    "no-title": {"title": "", "original_title": ""},
    "null-title": {"title": None, "original_title": None},
    "no-poster": {"poster_path": None},
    "bad-poster": {"poster_path": "https://evil.example/p.jpg"},
    "votes-0": {"vote_count": 0},
    "votes-99": {"vote_count": 99},
    "votes-missing": {"vote_count": None},
    "votes-string": {"vote_count": "500"},
    "votes-float": {"vote_count": 500.0},
    "votes-bool": {"vote_count": True},
}
GOOD = {
    "korean": {},
    "english-title": {"title": "WALL·E", "original_title": "WALL·E"},
    "number-title": {"title": "1917", "original_title": "1917"},
    "original-title-only": {"title": None, "original_title": "Oldboy"},
    "votes-100": {"vote_count": RECOMMENDATION_MIN_VOTES},
    "korean-film": {"original_language": "ko", "original_title": "기생충"},
    "foreign-film": {"original_language": "tr", "original_title": "İki Aile Arasında"},
}


@pytest.mark.parametrize("over", BAD.values(), ids=BAD.keys())
def test_policy_a_rejects(over):
    assert recommendable(parse_movie(tmdb_movie(1, **over))) is False


@pytest.mark.parametrize("over", GOOD.values(), ids=GOOD.keys())
def test_policy_a_accepts(over):
    assert recommendable(parse_movie(tmdb_movie(1, **over))) is True


def test_contains_hangul():
    assert contains_hangul("우주 SF") and contains_hangul("A 한 B")
    assert not any(contains_hangul(v) for v in ("Space", "ㅋㅋ", "", None, 3, ["한"]))


# --- 21: the seven recommendation lists ------------------------------------------------------

# TMDB order 5, 2, 1, 4, 3: 2 and 4 fail the policy, 6 is adult, 1 repeats (dropped).
CATALOG = [
    tmdb_movie(5, vote_average=9.0),
    tmdb_movie(2, overview="Bir film."),
    tmdb_movie(1, vote_average=8.8),
    tmdb_movie(4, vote_count=99),
    tmdb_movie(6, adult=True),
    tmdb_movie(1, vote_average=8.8),
    tmdb_movie(3, vote_average=8.6),
]
SOURCE = {"popular": "/movie/popular", "genres": "/discover/movie", "curation": "/discover/movie",
          "taste": "/discover/movie", "my_ott": "/discover/movie", "classics": "/movie/top_rated",
          "similar": "/movie/157336/similar", "trending": "/trending/movie/day",
          "now_playing": "/movie/now_playing"}  # fmt: skip


def get(client, name, query=""):
    if name == "similar":
        return client.get("/api/movies/157336/similar" + (f"?{query}" if query else ""))
    return client.get(url(name, query))


@pytest.mark.parametrize("name", SOURCE)
def test_recommendation_lists_keep_only_policy_a(client, fake_tmdb, name):
    fake_tmdb.route(SOURCE[name], tmdb_page(CATALOG))
    for i in range(1, 7):
        fake_tmdb.route(f"/movie/{i}/watch/providers", offers(flatrate=[8]))
    body = get(client, name).json()
    assert ids(body) == [5, 1, 3]  # passing titles, source order (classics: rating order)
    assert (body["total"], body["total_pages"], body["has_next"]) == (3, 1, False)
    keys = PAGE_KEYS if name != "similar" else PAGE_KEYS - {"section", "state"}
    assert set(body) == keys and body["truncated"] is False
    assert "overview" not in body["items"][0]  # DTO unchanged


def test_my_ott_checks_ott_only_for_passing_titles(client, fake_tmdb):
    fake_tmdb.route("/discover/movie", tmdb_page(CATALOG + [tmdb_movie(7), tmdb_movie(8)]))
    for i in range(1, 9):
        fake_tmdb.route(f"/movie/{i}/watch/providers", offers(flatrate=[8]))
    fake_tmdb.route("/movie/7/watch/providers", offers(rent=[8], buy=[356]))  # not flatrate
    fake_tmdb.route("/movie/8/watch/providers", offers(flatrate=[337]))  # not subscribed
    assert ids(client.get(url("my_ott")).json()) == [5, 1, 3]
    assert [fake_tmdb.count(f"/movie/{i}/watch/providers") for i in (2, 4, 6)] == [0, 0, 0]
    assert all(fake_tmdb.count(f"/movie/{i}/watch/providers") == 1 for i in (1, 3, 5, 7, 8))


def test_my_ott_all_failing_quality_stays_within_five_pages(client, fake_tmdb):
    def page(params):
        n = int(params["page"])
        return tmdb_page([tmdb_movie(n * 100 + i, vote_count=5) for i in range(20)], n, 400)

    fake_tmdb.route("/discover/movie", page)
    body = client.get(url("my_ott")).json()
    assert body["items"] == [] and body["state"] == "empty" and body["truncated"] is True
    assert fake_tmdb.count("/discover/movie") == 5
    assert not [c for c in fake_tmdb.calls if c[0].endswith("/watch/providers")]


def test_taste_filters_every_source_and_still_drops_watched(client, fake_tmdb):
    uid = user_id(client)
    add_record(uid, 9401, "watched", rating_half=9)
    add_record(uid, 5, "watched")
    fake_tmdb.route(
        "/movie/9401/recommendations",
        tmdb_page([tmdb_movie(11, overview="An English overview."), tmdb_movie(12), tmdb_movie(5)]),
    )
    fake_tmdb.route("/discover/movie", tmdb_page([tmdb_movie(12), tmdb_movie(13, vote_count=0),
                                                  tmdb_movie(14)]))  # fmt: skip
    body = client.get(url("taste")).json()
    assert ids(body) == [12, 14]  # 11/13 fail, 5 watched, 12 once (recommendation reason)
    assert body["items"][0]["reason"].startswith("높게 평가한 영화")
    assert fake_tmdb.params("/discover/movie")[0]["vote_count.gte"] == "100"


def test_classics_is_not_loosened(client, fake_tmdb):
    add_record(user_id(client), 3, "watched")
    fake_tmdb.route("/movie/top_rated", tmdb_page(CATALOG))
    assert ids(client.get(url("classics")).json()) == [5, 1]  # rating order, 3 watched
    assert fake_tmdb.count("/movie/top_rated") == 1  # TMDB's own selection, no extra source


def test_genre_and_theme_conditions_are_kept(client, fake_tmdb):
    fake_tmdb.route("/discover/movie", tmdb_page(CATALOG))
    client.get(url("genres"))
    client.get("/api/home/sections/curation?theme_id=lingering")
    client.get("/api/home/sections/curation?theme_id=space")
    genre, lingering, space = fake_tmdb.params("/discover/movie")
    assert (genre["with_genres"], genre["vote_count.gte"]) == ("878", "100")
    assert (lingering["with_genres"], lingering["vote_count.gte"]) == ("18", "1000")
    assert (space["with_keywords"], space["vote_count.gte"]) == ("9882|3801|14626", "200")
    assert all("with_genres" not in p for p in (space,))  # no other genre added to a theme


def test_similar_drops_the_source_movie_and_keeps_404(client, fake_tmdb):
    fake_tmdb.route(
        "/movie/157336/similar",
        tmdb_page(
            [tmdb_movie(157336), tmdb_movie(3), tmdb_movie(2, poster_path=None), tmdb_movie(1)]
        ),
    )
    assert ids(client.get("/api/movies/157336/similar").json()) == [3, 1]
    assert client.get("/api/movies/999/similar").status_code == 404
    fake_tmdb.route("/movie/158/similar", tmdb_page([]))
    body = client.get("/api/movies/158/similar").json()
    assert (body["items"], body["total"]) == ([], 0)


def test_personal_fields_stay_on_recommendations(client, fake_tmdb):
    add_record(user_id(client), 1, "bookmarked")
    fake_tmdb.route("/movie/popular", tmdb_page(CATALOG))
    item = client.get(url("popular")).json()["items"][1]
    assert (item["id"], item["bookmarked"], item["watched"]) == (1, True, False)


# --- 22: pagination --------------------------------------------------------------------------


def pages(fake, good: set[int], total_pages: int, path="/movie/popular"):
    """TMDB page n holds ids n*100..n*100+19; only ids in `good` pass the policy."""

    def respond(params):
        n = int(params["page"])
        movies = [tmdb_movie(i) if i in good else tmdb_movie(i, overview="No translation.")
                  for i in range(n * 100, n * 100 + 20)]  # fmt: skip
        return tmdb_page(movies, n, total_results=total_pages * 20)

    fake.route(path, respond)


def test_short_first_page_reads_further_pages(client, fake_tmdb):
    good = {100, 105, 110, 115, 200, 205, 210, 215, 300, 305, 310, 315}
    pages(fake_tmdb, good, total_pages=3)
    body = client.get(url("popular", "page_size=10")).json()
    assert ids(body) == [100, 105, 110, 115, 200, 205, 210, 215, 300, 305]
    assert body["has_next"] is True and fake_tmdb.count("/movie/popular") == 3
    assert (body["total"], body["total_pages"]) == (12, 2)  # every TMDB page read: exact


def test_all_pages_read_gives_the_exact_total(client, fake_tmdb):
    pages(fake_tmdb, {100, 101, 102, 200, 201}, total_pages=3)  # page 3: nothing passes
    second = client.get(url("popular", "page_size=3&page=2")).json()
    assert ids(second) == [200, 201] and second["has_next"] is False
    assert (second["total"], second["total_pages"], second["truncated"]) == (5, 2, False)
    beyond = client.get(url("popular", "page_size=3&page=3")).json()
    assert beyond["items"] == [] and beyond["has_next"] is False


def test_page_sizes_read_one_sequence(client, fake_tmdb):
    good = {i for n in (1, 2, 3) for i in range(n * 100, n * 100 + 20) if i % 3}
    pages(fake_tmdb, good, total_pages=3)
    whole = ids(client.get(url("popular", "page_size=20")).json())
    home = ids(client.get(url("popular", "page_size=10")).json())
    by5 = [
        i
        for p in (1, 2, 3, 4)
        for i in ids(client.get(url("popular", f"page_size=5&page={p}")).json())
    ]  # noqa: E501
    assert home == whole[:10] and by5 == whole and len(set(by5)) == 20


def test_tmdb_total_is_not_reused_while_pages_are_unread(client, fake_tmdb):
    pages(fake_tmdb, set(range(100, 400)), total_pages=3)  # every title passes
    first = client.get(url("popular", "page_size=10")).json()
    assert (first["total"], first["total_pages"], first["has_next"]) == (None, None, True)
    last = client.get(url("popular", "page_size=50")).json()  # all 3 pages read
    assert (last["total"], last["total_pages"]) == (60, 2)
    pages(fake_tmdb, set(), total_pages=3, path="/discover/movie")
    assert client.get("/api/movies").json()["total"] == 60  # browse (no filter): TMDB's count


def test_scan_limit_and_truncation(client, fake_tmdb):
    pages(fake_tmdb, {100}, total_pages=40)  # one passing title, then nothing
    body = client.get(url("popular")).json()
    assert ids(body) == [100] and body["has_next"] is False
    assert (body["total"], body["truncated"]) == (None, True)
    assert fake_tmdb.count("/movie/popular") == 25  # LIST_MAX_PAGES, unchanged


def test_nothing_passing_is_empty_and_an_outage_is_an_error(client, fake_tmdb):
    fake_tmdb.route("/movie/popular", tmdb_page([tmdb_movie(1, vote_count=3)]))
    body = client.get(url("popular")).json()
    assert (body["state"], body["items"], body["total"]) == ("empty", [], 0)
    fake_tmdb.route("/movie/top_rated", (503, {}))
    assert client.get(url("classics")).status_code == 503


# --- 23: information lists, search and records keep low-quality titles -----------------------

POOR = [tmdb_movie(9201, overview=None, vote_count=0, poster_path=None),
        tmdb_movie(9202, title="สองโลก", original_title="สองโลก", overview="ภาษาไทย", vote_count=4)]  # fmt: skip  # noqa: E501


def test_trending_now_playing_and_upcoming_are_filtered_too(client, fake_tmdb):
    """R4 (was R3 test_information_lists_are_unchanged): the same POOR titles now drop out."""
    for path in ("/trending/movie/day", "/movie/now_playing", "/movie/upcoming"):
        fake_tmdb.route(path, tmdb_page(POOR))
    for i in (9201, 9202):
        fake_tmdb.route(f"/movie/{i}/release_dates", kr_dates((3, "2026-12-24")))
    for name in ("trending", "now_playing", "upcoming"):
        body = client.get(url(name)).json()
        assert (body["items"], body["state"], body["total"]) == ([], "empty", 0)


def test_favorite_artist_movies_are_unchanged(client, fake_tmdb):
    from tests.test_home import add_favorite

    add_favorite(user_id(client), 9203, "감독", "2026-12-10T00:00:00.000000Z")
    fake_tmdb.route("/person/9203/movie_credits", {"cast": POOR, "crew": []})
    assert set(ids(client.get(url("artists")).json())) == {9201, 9202}
    films = client.get("/api/people/9203/movies").json()["items"]
    assert {f["movie"]["id"] for f in films} == {9201, 9202}


def test_search_and_browse_are_unchanged(client, fake_tmdb):
    fake_tmdb.route("/discover/movie", tmdb_page(POOR))
    fake_tmdb.route("/search/movie", tmdb_page(POOR[1:]))
    for i in (9201, 9202):
        fake_tmdb.route(f"/movie/{i}/watch/providers", offers(flatrate=[8]))
    assert set(ids(client.get("/api/movies").json())) == {9201, 9202}
    assert ids(client.get("/api/movies?q=สองโลก").json()) == [9202]
    assert set(ids(client.get("/api/movies?scope=my_ott").json())) == {9201, 9202}


def test_records_and_detail_keep_low_quality_titles(client, fake_tmdb):
    film(fake_tmdb, 9204, overview=None, vote_count=0, poster_path=None)
    film(fake_tmdb, 9205, title="สองโลก", original_title="สองโลก", overview="ภาษาไทย")
    detail = client.get("/api/movies/9204").json()
    assert not detail["overview"] and detail["poster_url"] is None  # existing fallbacks
    ticket = watch(client, 9204)
    assert ticket.status_code == 200 and ticket.json()["ticket_number"] == "000001"
    assert rate(client, 2.5, 9204).status_code == 200
    assert bookmark(client, 9205).status_code == 200
    assert watched_ids(client) == [9204] and watchlist_ids(client) == [9205]
    report = client.get("/api/me/report").json()  # FGL-08: low-quality titles still count
    assert (report["watched_count"], report["runtime_minutes"]) == (1, 169)


# --- R4: trending (T-xx) ---------------------------------------------------------------------


def ranks(body: dict) -> list[int]:
    return [m["rank"] for m in body["items"]]


@pytest.mark.parametrize("period", ["day", "week"])
def test_trending_ranks_follow_the_filter(client, fake_tmdb, period):  # T-01..04
    fake_tmdb.route(f"/trending/movie/{period}", tmdb_page(CATALOG))
    body = client.get(url("trending", f"period={period}")).json()
    assert (ids(body), ranks(body)) == ([5, 1, 3], [1, 2, 3])  # TMDB order, no rank gaps
    assert (body["total"], body["has_next"], body["truncated"]) == (3, False, False)


def test_trending_reads_on_until_ten_then_stops(client, fake_tmdb):  # T-05, T-06
    good = {100, 105, 110, 115, 200, 201, 202, 203, 204, 205, 206, 207}
    pages(fake_tmdb, good, total_pages=5, path="/trending/movie/day")
    body = client.get(url("trending")).json()
    assert ids(body) == [100, 105, 110, 115, 200, 201, 202, 203, 204, 205]
    assert ranks(body) == list(range(1, 11)) and fake_tmdb.count("/trending/movie/day") == 2
    assert (body["total"], body["has_next"], body["truncated"]) == (10, False, False)


def test_trending_scan_limit_and_short_lists(client, fake_tmdb):  # T-07, T-08, T-09
    pages(fake_tmdb, {100, 300}, total_pages=40, path="/trending/movie/day")
    capped = client.get(url("trending")).json()
    assert ids(capped) == [100, 300] and fake_tmdb.count("/trending/movie/day") == 5
    assert (capped["total"], capped["total_pages"], capped["truncated"]) == (None, None, True)
    pages(fake_tmdb, {100, 200}, total_pages=2, path="/trending/movie/week")  # all read
    short = client.get(url("trending", "period=week")).json()
    assert (ids(short), short["total"], short["truncated"]) == ([100, 200], 2, False)
    fake_tmdb.route("/movie/popular", tmdb_page([]))
    fake_tmdb.route("/trending/movie/day", tmdb_page([tmdb_movie(1, vote_count=1)]))
    cache.clear()
    empty = client.get(url("trending")).json()
    assert (empty["state"], empty["items"], empty["total"]) == ("empty", [], 0)


def test_trending_pages_keep_ranks(client, fake_tmdb):  # T-10, T-11
    pages(fake_tmdb, set(range(100, 120)), total_pages=1, path="/trending/movie/day")
    first = client.get(url("trending", "page_size=5")).json()
    second = client.get(url("trending", "page_size=5&page=2")).json()
    third = client.get(url("trending", "page_size=5&page=3")).json()
    assert (ranks(first), ranks(second), third["items"]) == ([1, 2, 3, 4, 5], [6, 7, 8, 9, 10], [])
    assert not set(ids(first)) & set(ids(second)) and second["has_next"] is False
    assert first["has_next"] is True and first["total"] == second["total"] == 10


def test_trending_failures(client, fake_tmdb):  # R4 T-12 (R5 T-01, T-06)
    fake_tmdb.route("/trending/movie/day", (503, {}))
    assert client.get(url("trending")).status_code == 503

    def later_page_fails(params):
        if params["page"] == "2":
            return (503, {})
        return tmdb_page([tmdb_movie(1), tmdb_movie(2, vote_count=1)], 1, total_results=60)

    fake_tmdb.route("/trending/movie/week", later_page_fails)
    body = client.get(url("trending", "period=week")).json()
    assert ids(body) == [1] and (body["truncated"], body["total"]) == (True, None)


def test_trending_day_and_week_are_cached_apart(client, fake_tmdb):  # T-13
    fake_tmdb.route("/trending/movie/day", tmdb_page([tmdb_movie(1)]))
    fake_tmdb.route("/trending/movie/week", tmdb_page([tmdb_movie(2)]))
    for _ in range(2):
        assert ids(client.get(url("trending", "period=day")).json()) == [1]
        assert ids(client.get(url("trending", "period=week")).json()) == [2]
    assert fake_tmdb.count("/trending/movie/day") == fake_tmdb.count("/trending/movie/week") == 1


# --- R4: now playing (N-xx) ------------------------------------------------------------------


def test_now_playing_request_and_paging(client, fake_tmdb):  # N-02, N-04..N-07
    good = {i for n in (1, 2, 3) for i in range(n * 100, n * 100 + 20) if i % 4 == 0}
    pages(fake_tmdb, good, total_pages=3, path="/movie/now_playing")
    whole = client.get(url("now_playing")).json()
    params = fake_tmdb.params("/movie/now_playing")[0]
    assert (params["language"], params["region"]) == ("ko-KR", "KR")
    assert ids(whole) == sorted(good)[:20] and fake_tmdb.count("/movie/now_playing") == 3
    assert ids(client.get(url("now_playing", "page_size=10")).json()) == ids(whole)[:10]
    nxt = client.get(url("now_playing", "page_size=10&page=2")).json()
    assert ids(nxt) == sorted(good)[10:] and nxt["has_next"] is False and nxt["total"] == 15
    pages(fake_tmdb, set(), total_pages=40, path="/movie/now_playing")
    cache.clear()
    capped = client.get(url("now_playing")).json()
    assert capped["items"] == [] and capped["truncated"] is True and capped["total"] is None
    assert fake_tmdb.count("/movie/now_playing") == 3 + 25  # LIST_MAX_PAGES unchanged
    fake_tmdb.route("/movie/now_playing", (503, {}))
    cache.clear()
    assert client.get(url("now_playing")).status_code == 503  # N-08


# --- R4: upcoming (U-xx) ---------------------------------------------------------------------


def test_upcoming_filters_before_the_date_lookup(client, fake_tmdb):  # R5 U-01..U-11
    """R5: no vote floor for upcoming (R4 left out 3 with 99 votes); the rest is unchanged."""
    first = [tmdb_movie(1), tmdb_movie(2, overview="Soon."), tmdb_movie(3, vote_count=99),
             tmdb_movie(4, vote_count=100), tmdb_movie(5, poster_path=None),
             tmdb_movie(6, vote_count=0), tmdb_movie(7, vote_count=1),
             tmdb_movie(8, title="", original_title=""), tmdb_movie(9, adult=True)]  # fmt: skip
    second = [tmdb_movie(6, vote_count=0), tmdb_movie(10, poster_path="/x.gif")]

    def respond(params):
        return tmdb_page(first if params["page"] == "1" else second, int(params["page"]), 40)

    fake_tmdb.route("/movie/upcoming", respond)
    days = {1: "24", 2: "11", 3: "12", 4: "20", 5: "13", 6: "21", 7: "15", 8: "16", 9: "17",
            10: "18"}  # fmt: skip
    for i, day in days.items():
        fake_tmdb.route(f"/movie/{i}/release_dates", kr_dates((3, f"2026-12-{day}")))
    body = client.get(url("upcoming")).json()
    assert [(m["id"], m["kr_release_date"]) for m in body["items"]] == [
        (3, "2026-12-12"), (7, "2026-12-15"), (4, "2026-12-20"), (6, "2026-12-21"),
        (1, "2026-12-24")]  # fmt: skip  # 0/1/99/100 votes all in, date order, 6 once
    assert [fake_tmdb.count(f"/movie/{i}/release_dates") for i in (2, 5, 8, 9, 10)] == [0] * 5
    assert fake_tmdb.count("/movie/6/release_dates") == 1  # looked up once despite 2 pages
    assert body["items"][3]["rating"] is None  # 0 votes: null rating, as before
    fake_tmdb.route("/movie/upcoming", (503, {}))
    cache.clear()
    assert client.get(url("upcoming")).status_code == 503  # U-20: outage, not empty


def test_upcoming_empty_limit_and_home_row(client, fake_tmdb):  # U-10, U-13, U-14
    pages(fake_tmdb, set(), total_pages=40, path="/movie/upcoming")
    body = client.get(url("upcoming")).json()
    assert (body["state"], body["items"], body["truncated"]) == ("empty", [], True)
    assert fake_tmdb.count("/movie/upcoming") == 5  # scan limit unchanged
    assert not [c for c in fake_tmdb.calls if c[0].endswith("/release_dates")]
    good = set(range(100, 125))
    pages(fake_tmdb, good, total_pages=2, path="/movie/upcoming")
    for i in good:
        fake_tmdb.route(f"/movie/{i}/release_dates", kr_dates((3, f"2026-12-{i - 89}")))
    cache.clear()
    whole = ids(client.get(url("upcoming")).json())
    assert (
        whole == sorted(good)[:20]
        and ids(client.get(url("upcoming", "page_size=10")).json()) == whole[:10]
    )


def test_recommendable_is_the_one_shared_check():  # C-01
    from app.services import home, movies, quality

    assert home.recommendable is quality.recommendable
    assert "recommendable" in movies.similar.__code__.co_names


def test_taste_context_contract_after_the_merge(client, fake_tmdb):  # A-10
    from app.core.db import SessionLocal
    from app.services.report import taste_context

    film(fake_tmdb, 9206, overview=None, vote_count=0)  # not recommendable, still counted
    watch(client, 9206)
    api = client.get("/api/me/report").json()
    with SessionLocal() as db:
        data, rev = taste_context(db, user_id(client), None)
    assert rev == api["revision"] and len(rev) == 64
    assert (data["watched_count"], data["runtime_minutes"]) == (api["watched_count"], 169)
    assert set(data) == set(api) - {"revision"}  # same fields; revision returned separately


# --- R5: upcoming without the vote floor; the other nine keep it ------------------------------

NO_FLOOR = {"votes-0": ({"vote_count": 0}, True), "votes-99": ({"vote_count": 99}, True),
            "no-poster": ({"poster_path": None}, False),
            "bad-poster": ({"poster_path": "https://evil.example/p.jpg"}, False),
            "foreign-overview": ({"overview": "Coming soon."}, False),
            "no-title": ({"title": "", "original_title": ""}, False),
            "english-title": ({"title": "F1", "original_title": "F1", "vote_count": 0}, True)}  # fmt: skip  # noqa: E501


@pytest.mark.parametrize("case", NO_FLOOR.values(), ids=NO_FLOOR.keys())
def test_policy_a_without_the_vote_floor(case):  # Q-03..Q-09
    over, expected = case
    assert recommendable(parse_movie(tmdb_movie(1, **over)), min_votes=0) is expected
    assert recommendable(parse_movie(tmdb_movie(1, vote_count=99))) is False  # Q-01 default
    assert recommendable(parse_movie(tmdb_movie(1, vote_count=100))) is True  # Q-02


@pytest.mark.parametrize("name", SOURCE)
def test_the_other_sections_keep_the_vote_floor(client, fake_tmdb, name):
    fake_tmdb.route(SOURCE[name], tmdb_page([tmdb_movie(31, vote_count=99),
                                             tmdb_movie(32, vote_count=100)]))  # fmt: skip
    for i in (31, 32):
        fake_tmdb.route(f"/movie/{i}/watch/providers", offers(flatrate=[8]))
    assert ids(get(client, name).json()) == [32]


# --- R5: trending outage before any title passed is an error, not an empty list ---------------

BAD_PAGE = {"503": ((503, {}), 503), "502": ((200, b"not json"), 502)}


def trending_pages(fake, failing: int, good: set[int], response):
    def respond(params):
        n = int(params["page"])
        if n == failing:
            return response
        movies = [tmdb_movie(i) if i in good else tmdb_movie(i, vote_count=3)
                  for i in range(n * 100, n * 100 + 20)]  # fmt: skip
        return tmdb_page(movies, n, total_results=200)

    fake.route("/trending/movie/day", respond)


@pytest.mark.parametrize("bad", BAD_PAGE.values(), ids=BAD_PAGE.keys())
@pytest.mark.parametrize("failing", [1, 2, 4], ids=["page1", "page2", "page4"])
def test_trending_outage_with_nothing_found_is_an_error(client, fake_tmdb, bad, failing):
    trending_pages(fake_tmdb, failing, set(), bad[0])  # T-01..T-05: pages before all fail
    assert client.get(url("trending")).status_code == bad[1]
    requested = {int(q["page"]) for q in fake_tmdb.params("/trending/movie/day")}
    assert requested == set(range(1, failing + 1))  # stops at the failure (503 is retried)


@pytest.mark.parametrize("bad", BAD_PAGE.values(), ids=BAD_PAGE.keys())
def test_trending_outage_after_some_titles_is_partial(client, fake_tmdb, bad):  # T-06, T-07
    trending_pages(fake_tmdb, 3, {100, 205}, bad[0])
    body = client.get(url("trending")).json()
    assert (ids(body), ranks(body)) == ([100, 205], [1, 2])
    assert (body["truncated"], body["total"], body["total_pages"], body["has_next"]) == (
        True, None, None, False)  # fmt: skip


def test_trending_recovers_after_an_outage(client, fake_tmdb):  # T-09, T-10
    trending_pages(fake_tmdb, 2, set(), (503, {}))
    assert client.get(url("trending")).status_code == 503
    trending_pages(fake_tmdb, 0, set(), None)  # TMDB back, still nothing passes: 5-page cap
    capped = client.get(url("trending")).json()
    assert (capped["items"], capped["truncated"], capped["total"]) == ([], True, None)
    trending_pages(fake_tmdb, 0, set(range(100, 110)), None)
    cache.clear()
    assert ranks(client.get(url("trending")).json()) == list(range(1, 11))
