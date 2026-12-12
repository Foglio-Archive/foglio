"""FGL-07: watched (ticket), ratings and watchlist (03 §5, 04 §4.4 / §7)."""

import itertools
import json
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import event, func, select, update
from sqlalchemy.orm import Session

from app.core import clock as clock_module
from app.core.cache import cache
from app.core.db import SessionLocal
from app.models import Movie, MovieCredit, MovieGenre, User, UserMovieRecord
from app.services import records as records_service
from app.services.snapshots import write_movie_snapshot
from tests.conftest import new_client, onboarded_client, register
from tests.test_auth import parallel
from tests.test_home import mapping, offers  # noqa: F401 - fixture
from tests.test_movies import movie_detail, setup_detail, user_id

MOVIE = 157336


@pytest.fixture
def client(mail, fake_tmdb, mapping):  # noqa: F811 - fixture
    return onboarded_client(mail, providers=("netflix",))


def film(fake, *ids, **over) -> None:
    """TMDB detail / release / providers / videos routes for each movie id."""
    for i in ids:
        setup_detail(fake, i, base=movie_detail(i, **over))


def watch(client, movie_id=MOVIE):
    return client.put(f"/api/me/watched/{movie_id}")


def rate(client, rating, movie_id=MOVIE):
    return client.put(f"/api/me/watched/{movie_id}/rating", json={"rating": rating})


def bookmark(client, movie_id=MOVIE):
    return client.put(f"/api/me/watchlist/{movie_id}")


def row(uid: str, movie_id=MOVIE) -> UserMovieRecord | None:
    with SessionLocal() as db:
        return db.get(UserMovieRecord, (uid, movie_id))


def next_no(uid: str) -> int:
    with SessionLocal() as db:
        return db.get(User, uid).next_ticket_no


def watched_ids(client, query="") -> list[int]:
    return [i["movie"]["id"] for i in client.get(f"/api/me/watched?{query}").json()["items"]]


def watchlist_ids(client, query="") -> list[int]:
    return [i["movie"]["id"] for i in client.get(f"/api/me/watchlist?{query}").json()["items"]]


# --- watched / ticket -----------------------------------------------------------------------


def test_first_watch_issues_a_ticket_and_stores_the_snapshot(client, fake_tmdb):
    film(fake_tmdb, MOVIE)
    res = watch(client)
    assert res.status_code == 200
    body = res.json()
    assert body["watched"] is True and body["bookmarked"] is False
    assert body["ticket_number"] == "000001" and uuid.UUID(body["ticket_id"]).version == 4
    assert body["watched_date"] == "2026-12-10" and body["personal_rating"] is None
    uid = user_id(client)
    assert next_no(uid) == 2
    rec = row(uid)
    assert rec.watched_at == "2026-12-10T03:00:00.000000Z" and rec.bookmarked_at is None
    with SessionLocal() as db:
        movie = db.get(Movie, MOVIE)
        assert (movie.title, movie.runtime_minutes, movie.primary_genre_id) == (
            f"영화 {MOVIE}",
            169,
            878,
        )
        assert movie.poster_path == f"/p{MOVIE}.jpg"
        genres = db.scalars(
            select(MovieGenre.genre_id)
            .where(MovieGenre.movie_id == MOVIE)
            .order_by(MovieGenre.position)
        ).all()
        assert genres == [878, 18]
        roles = db.execute(
            select(MovieCredit.role, func.count())
            .where(MovieCredit.movie_id == MOVIE)
            .group_by(MovieCredit.role)
        )
        assert dict(roles.all()) == {"director": 1, "actor": 10}


def test_watched_date_is_the_kst_calendar_day(client, fake_tmdb, clock):
    film(fake_tmdb, 1, 2)
    clock.t = clock.t.replace(hour=14, minute=59, second=59)  # 23:59:59 KST
    assert watch(client, 1).json()["watched_date"] == "2026-12-10"
    clock.advance(seconds=1)  # 00:00:00 KST next day
    assert watch(client, 2).json()["watched_date"] == "2026-12-11"


def test_repeat_put_keeps_ticket_date_and_rating(client, fake_tmdb, clock):
    film(fake_tmdb, MOVIE)
    first = watch(client).json()
    rate(client, 4.5)
    clock.advance(hours=13)  # next KST day, session still valid
    calls = len(fake_tmdb.calls)
    again = watch(client).json()
    assert again == first | {"personal_rating": 4.5}
    assert len(fake_tmdb.calls) == calls  # already watched: no TMDB call
    assert next_no(user_id(client)) == 2


def test_ticket_numbers_are_per_user_and_never_truncated(mail, fake_tmdb, client):
    film(fake_tmdb, 1, 2, 3)
    assert [watch(client, i).json()["ticket_number"] for i in (1, 2, 3)] == [
        "000001",
        "000002",
        "000003",
    ]
    other = onboarded_client(mail)
    assert watch(other, 2).json()["ticket_number"] == "000001"
    with SessionLocal() as db:
        db.execute(update(User).where(User.id == user_id(other)).values(next_ticket_no=1234567))
        db.commit()
    assert watch(other, 3).json()["ticket_number"] == "1234567"


def test_concurrent_watches_of_different_movies_get_distinct_numbers(client, fake_tmdb):
    ids = list(range(1, 9))
    film(fake_tmdb, *ids)
    it = iter(ids)
    out = parallel(8, lambda: watch(client, next(it)))
    assert all(r.status_code == 200 for r in out)
    assert sorted(int(r.json()["ticket_number"]) for r in out) == ids
    assert len({r.json()["ticket_id"] for r in out}) == 8
    assert next_no(user_id(client)) == 9


def test_concurrent_watches_of_one_movie_issue_one_ticket(client, fake_tmdb):
    film(fake_tmdb, MOVIE)
    out = parallel(8, lambda: watch(client))
    assert {r.status_code for r in out} == {200}
    assert len({(r.json()["ticket_id"], r.json()["ticket_number"]) for r in out}) == 1
    assert next_no(user_id(client)) == 2


def test_concurrent_users_do_not_share_numbers(mail, fake_tmdb, client):
    film(fake_tmdb, 1, 2, 3, 4)
    other = onboarded_client(mail)
    jobs = iter([(c, m) for m in (1, 2, 3, 4) for c in (client, other)])
    out = parallel(8, lambda: (lambda c, m: (c, watch(c, m)))(*next(jobs)))
    for who in (client, other):
        numbers = sorted(int(r.json()["ticket_number"]) for c, r in out if c is who)
        assert numbers == [1, 2, 3, 4]


def test_unwatch_then_rewatch_issues_a_new_ticket(client, fake_tmdb):
    film(fake_tmdb, MOVIE)
    first = watch(client).json()
    rate(client, 3.0)
    assert client.delete(f"/api/me/watched/{MOVIE}").status_code == 204
    assert client.delete(f"/api/me/watched/{MOVIE}").status_code == 204  # repeat
    assert row(user_id(client)) is None
    second = watch(client).json()
    assert second["ticket_number"] == "000002" and second["ticket_id"] != first["ticket_id"]
    assert second["personal_rating"] is None


def test_bookmark_becomes_watched_and_is_not_restored(client, fake_tmdb):
    film(fake_tmdb, MOVIE)
    assert bookmark(client).json()["bookmarked"] is True
    body = watch(client).json()
    assert body["watched"] is True and body["bookmarked"] is False
    rec = row(user_id(client))
    assert rec.status == "watched" and rec.bookmarked_at is None
    client.delete(f"/api/me/watched/{MOVIE}")
    assert row(user_id(client)) is None  # no automatic bookmark


def test_failure_inside_the_transaction_rolls_everything_back(client, fake_tmdb, monkeypatch):
    fresh = 31337  # never stored by another test
    film(fake_tmdb, fresh)
    real = records_service.clock.kst_date

    def boom(_at):  # fails after the snapshot write and the ticket counter increment
        raise RuntimeError("disk full")

    monkeypatch.setattr(records_service.clock, "kst_date", boom)
    with pytest.raises(RuntimeError):
        watch(client, fresh)
    monkeypatch.setattr(records_service.clock, "kst_date", real)
    uid = user_id(client)
    assert next_no(uid) == 1 and row(uid, fresh) is None
    with SessionLocal() as db:
        assert db.get(Movie, fresh) is None  # the snapshot was rolled back too
    assert watch(client, fresh).json()["ticket_number"] == "000001"


def test_tmdb_outage_keeps_records_and_idempotency(mail, client, fake_tmdb):
    film(fake_tmdb, MOVIE)
    ticket = watch(client).json()
    rate(client, 4.0)
    cache.clear()
    unseen = 424242  # never stored by any test
    for path in [f"/movie/{MOVIE}", f"/movie/{MOVIE}/release_dates", "/configuration",
                 f"/movie/{unseen}"]:  # fmt: skip
        fake_tmdb.route(path, (503, {}))
    assert watch(client).json() == ticket | {"personal_rating": 4.0}
    listed = client.get("/api/me/watched").json()
    assert [i["record"]["ticket_id"] for i in listed["items"]] == [ticket["ticket_id"]]
    assert listed["items"][0]["movie"]["poster_url"].endswith(f"/p{MOVIE}.jpg")
    res = watch(client, unseen)  # never stored: cannot be verified now
    assert res.status_code == 503 and res.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    other = onboarded_client(mail)  # stored snapshot: usable while TMDB is down
    assert watch(other).json()["ticket_number"] == "000001"
    assert bookmark(other, unseen).status_code == 503


def test_unknown_and_adult_movies_are_not_found(client, fake_tmdb):
    film(fake_tmdb, 7, adult=True)
    for movie_id in (999, 7):
        for put in (watch, bookmark):
            res = put(client, movie_id)
            assert res.status_code == 404 and res.json()["error"]["code"] == "NOT_FOUND"
    assert row(user_id(client), 999) is None and next_no(user_id(client)) == 1


# --- ratings --------------------------------------------------------------------------------


@pytest.mark.parametrize("half", range(1, 11))
def test_every_half_star_value(client, fake_tmdb, half):
    film(fake_tmdb, MOVIE)
    watch(client)
    body = rate(client, half / 2).json()
    assert body["personal_rating"] == half / 2 and row(user_id(client)).rating_half == half


def test_integer_rating_update_and_delete(client, fake_tmdb):
    film(fake_tmdb, MOVIE)
    watch(client)
    assert rate(client, 2).json()["personal_rating"] == 2.0  # JSON integer
    assert rate(client, 4.5).json()["personal_rating"] == 4.5
    path = f"/api/me/watched/{MOVIE}/rating"
    assert client.delete(path).status_code == 204
    assert row(user_id(client)).rating_half is None
    assert client.delete(path).status_code == 204  # already none
    assert client.delete("/api/me/watched/2/rating").status_code == 204  # not watched


@pytest.mark.parametrize(
    "body",
    [{"rating": "4.5"}, {"rating": True}, {"rating": False}, {"rating": None}, {"rating": 0},
     {"rating": 5.5}, {"rating": 4.7}, {"rating": -1}, {"rating": 0.25}, {"rating": 10},
     {}, {"rating": 4.5, "user_id": "x"}, {"rating": [4.5]}],
)  # fmt: skip
def test_invalid_ratings_are_422(client, fake_tmdb, body):
    film(fake_tmdb, MOVIE)
    watch(client)
    res = client.put(f"/api/me/watched/{MOVIE}/rating", json=body)
    assert res.status_code == 422 and res.json()["error"]["code"] == "VALIDATION_ERROR"
    assert row(user_id(client)).rating_half is None


def test_non_finite_rating_is_422(client, fake_tmdb):
    film(fake_tmdb, MOVIE)
    watch(client)
    for raw in ('{"rating": NaN}', '{"rating": Infinity}'):
        res = client.put(
            f"/api/me/watched/{MOVIE}/rating",
            content=raw,
            headers={"Content-Type": "application/json"},
        )
        assert res.status_code == 422


def test_rating_requires_a_watched_movie(client, fake_tmdb):
    film(fake_tmdb, MOVIE)
    res = rate(client, 4.0)
    assert res.status_code == 409 and res.json()["error"]["code"] == "WATCH_REQUIRED"
    bookmark(client)
    assert rate(client, 4.0).json()["error"]["code"] == "WATCH_REQUIRED"
    assert row(user_id(client)).rating_half is None


def test_concurrent_unwatch_and_rating_stay_consistent(client, fake_tmdb):
    film(fake_tmdb, MOVIE)
    uid = user_id(client)
    for _ in range(5):
        watch(client)
        unwatch = lambda: client.delete(f"/api/me/watched/{MOVIE}")  # noqa: E731
        jobs = iter([unwatch, lambda: rate(client, 4.5)])
        out = parallel(2, lambda jobs=jobs: next(jobs)())
        codes = sorted(r.status_code for r in out)
        rec = row(uid)
        if rec is None:  # delete last (rating 200 first) or delete first (rating 409)
            assert codes in ([200, 204], [204, 409])
        else:
            pytest.fail("unwatch always wins eventually; row must be gone")


# --- watchlist ------------------------------------------------------------------------------


def test_bookmark_is_idempotent_and_keeps_its_first_time(client, fake_tmdb, clock):
    film(fake_tmdb, MOVIE)
    assert bookmark(client).json() == {
        "movie_id": MOVIE, "watched": False, "bookmarked": True, "ticket_id": None,
        "ticket_number": None, "watched_date": None, "personal_rating": None,
    }  # fmt: skip
    clock.advance(hours=5)
    bookmark(client)
    assert row(user_id(client)).bookmarked_at == "2026-12-10T03:00:00.000000Z"
    item = client.get("/api/me/watchlist").json()["items"][0]
    assert item["bookmarked_at"] == "2026-12-10T03:00:00Z"
    path = f"/api/me/watchlist/{MOVIE}"
    assert client.delete(path).status_code == 204 and client.delete(path).status_code == 204
    assert row(user_id(client)) is None


def test_watchlist_rejects_watched_movies_and_leaves_tickets_alone(client, fake_tmdb):
    film(fake_tmdb, MOVIE)
    ticket = watch(client).json()
    res = bookmark(client)
    assert res.status_code == 409 and res.json()["error"]["code"] == "ALREADY_WATCHED"
    assert client.delete(f"/api/me/watchlist/{MOVIE}").status_code == 204
    assert row(user_id(client)).ticket_id == ticket["ticket_id"]


def test_concurrent_bookmark_and_watch_end_watched_with_one_ticket(client, fake_tmdb):
    ids = list(range(1, 6))
    film(fake_tmdb, *ids)
    uid = user_id(client)
    for movie_id in ids:
        jobs = iter([lambda m=movie_id: watch(client, m), lambda m=movie_id: bookmark(client, m)])
        out = parallel(2, lambda jobs=jobs: next(jobs)())
        assert {r.status_code for r in out} <= {200, 409}
        rec = row(uid, movie_id)
        assert rec.status == "watched" and rec.bookmarked_at is None
    assert next_no(uid) == 6


def test_watchlist_my_ott_is_flatrate_on_the_users_subscriptions(mail, client, fake_tmdb):
    film(fake_tmdb, 1, 2, 3)
    fake_tmdb.route("/movie/1/watch/providers", offers(flatrate=[8]))
    fake_tmdb.route("/movie/2/watch/providers", offers(buy=[8]))
    fake_tmdb.route("/movie/3/watch/providers", offers(flatrate=[356]))
    for i in (1, 2, 3):
        bookmark(client, i)
    other = onboarded_client(mail, providers=("wavve",))
    for i in (1, 3):
        bookmark(other, i)
    assert sorted(watchlist_ids(client)) == [1, 2, 3]
    mine = client.get("/api/me/watchlist?scope=my_ott").json()
    assert [i["movie"]["id"] for i in mine["items"]] == [1]
    assert mine["items"][0]["providers"][0] | {"logo_url": None} == {
        "provider_id": 8, "code": "netflix", "name": "", "logo_url": None,
        "types": ["flatrate"], "subscribed": True,
    }  # fmt: skip
    assert watchlist_ids(other, "scope=my_ott") == [3]
    res = client.get("/api/me/watchlist?scope=my_ott&provider_codes=wavve")
    assert res.status_code == 400 and res.json()["error"]["code"] == "INVALID_QUERY"
    # FGL-16-B: scope=all takes any filterable OTT, subscribed or not (wavve for this user).
    assert watchlist_ids(client, "provider_codes=wavve") == [3]
    assert client.get("/api/me/watchlist?provider_codes=bogus").status_code == 400


def test_watchlist_provider_failures(client, fake_tmdb):
    film(fake_tmdb, 1, 2)
    for i in (1, 2):
        bookmark(client, i)
    fake_tmdb.route("/movie/1/watch/providers", offers(flatrate=[8]))
    fake_tmdb.route("/movie/2/watch/providers", (503, {}))
    cache.clear()
    partial = client.get("/api/me/watchlist?scope=my_ott").json()
    assert [i["movie"]["id"] for i in partial["items"]] == [1]
    assert partial["truncated"] is True and partial["total"] is None
    everything = client.get("/api/me/watchlist").json()  # OTT failure: list still shown
    status = {i["movie"]["id"]: i["providers_status"] for i in everything["items"]}
    assert status == {1: "available", 2: "unavailable"}
    fake_tmdb.route("/movie/1/watch/providers", (503, {}))
    cache.clear()
    res = client.get("/api/me/watchlist?scope=my_ott")
    assert res.status_code == 503 and res.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"


def test_watchlist_my_ott_without_subscriptions_is_empty(mail, fake_tmdb, mapping):  # noqa: F811
    c = onboarded_client(mail, providers=())
    film(fake_tmdb, 1)
    bookmark(c, 1)
    body = c.get("/api/me/watchlist?scope=my_ott").json()
    assert body["items"] == [] and body["total"] == 0
    assert fake_tmdb.count("/movie/1/watch/providers") == 0


# --- list sorting and paging ----------------------------------------------------------------


def stored_movies(fake) -> None:
    """id: (title, release_date, TMDB vote_average, vote_count)."""
    specs = {1: ("다", "2001-01-01", 8.0, 100), 2: ("가", "2010-01-01", 6.0, 100),
             3: ("나", None, 9.0, 0), 4: ("라", "2005-01-01", 6.0, 50)}  # fmt: skip
    for i, (title, date, avg, votes) in specs.items():
        film(fake, i, title=title, release_date=date, vote_average=avg, vote_count=votes)


def test_watched_sorts(client, fake_tmdb, clock):
    stored_movies(fake_tmdb)
    for i in (1, 2, 3, 4):  # watched in this order, one hour apart
        watch(client, i)
        clock.advance(hours=1)
    rate(client, 4.0, 1)
    rate(client, 4.0, 3)
    rate(client, 2.0, 4)
    assert watched_ids(client) == [4, 3, 2, 1]
    assert watched_ids(client, "sort=oldest") == [1, 2, 3, 4]
    assert watched_ids(client, "sort=personal_rating") == [3, 1, 4, 2]  # tie: latest first
    assert watched_ids(client, "sort=tmdb_rating") == [1, 4, 2, 3]  # 3 has no votes: last


def test_watched_item_shape(client, fake_tmdb):
    film(fake_tmdb, MOVIE)
    watch(client)
    rate(client, 4.5)
    item = client.get("/api/me/watched").json()["items"][0]
    assert set(item) == {"movie", "record", "runtime_minutes", "directors",
                         "primary_genre_id", "primary_genre_name_en"}  # fmt: skip
    assert item["movie"]["genre_ids"] == [878, 18] and item["movie"]["watched"] is True
    assert item["movie"]["personal_rating"] == 4.5 == item["record"]["personal_rating"]
    assert item["runtime_minutes"] == 169 and item["primary_genre_id"] == 878
    assert item["primary_genre_name_en"] == "Science Fiction"
    assert [(d["id"], d["roles"]) for d in item["directors"]] == [(500, ["director"])]


def test_watchlist_sorts(client, fake_tmdb, clock):
    stored_movies(fake_tmdb)
    for i in (1, 2, 3, 4):
        bookmark(client, i)
        clock.advance(hours=1)
    assert watchlist_ids(client) == [4, 3, 2, 1]
    assert watchlist_ids(client, "sort=title") == [2, 3, 1, 4]
    assert watchlist_ids(client, "sort=rating") == [1, 4, 2, 3]  # tie 6.0: latest first
    assert watchlist_ids(client, "sort=release_desc") == [2, 4, 1, 3]  # no date: last


def test_paging_and_collection_total(client, fake_tmdb, clock):
    film(fake_tmdb, *range(1, 6))
    for i in range(1, 6):
        watch(client, i)
        clock.advance(minutes=1)
    pages = [client.get(f"/api/me/watched?page={n}&page_size=2").json() for n in (1, 2, 3, 4)]
    assert [[i["movie"]["id"] for i in p["items"]] for p in pages] == [[5, 4], [3, 2], [1], []]
    assert {(p["total"], p["total_pages"], p["collection_total"]) for p in pages} == {(5, 3, 5)}
    assert [p["has_next"] for p in pages] == [True, True, False, False]
    assert all(p["truncated"] is False for p in pages)


def test_empty_lists(client):
    watched = client.get("/api/me/watched").json()
    assert watched["items"] == [] and (watched["total"], watched["collection_total"]) == (0, 0)
    assert client.get("/api/me/watchlist").json()["items"] == []


def test_invalid_list_queries(client):
    for path in ("/api/me/watched?sort=title", "/api/me/watchlist?sort=oldest",
                 "/api/me/watched?page_size=51", "/api/me/watchlist?scope=mine"):  # fmt: skip
        assert client.get(path).status_code == 422


# --- isolation, auth, consistency -----------------------------------------------------------


def test_users_cannot_see_or_change_each_others_records(mail, client, fake_tmdb):
    film(fake_tmdb, MOVIE, 2)
    watch(client)
    rate(client, 5.0)
    bookmark(client, 2)
    other = onboarded_client(mail)
    assert other.get("/api/me/watched").json()["collection_total"] == 0
    assert other.get("/api/me/watchlist").json()["items"] == []
    assert rate(other, 1.0).status_code == 409
    assert other.delete(f"/api/me/watched/{MOVIE}").status_code == 204
    assert other.delete("/api/me/watchlist/2").status_code == 204
    assert other.delete(f"/api/me/watched/{MOVIE}/rating").status_code == 204
    uid = user_id(client)
    assert row(uid).rating_half == 10 and row(uid, 2).status == "bookmarked"


def test_auth_onboarding_and_csrf(mail, fake_tmdb, client):
    anonymous = new_client()
    calls = [("get", "/api/me/watched"), ("put", f"/api/me/watched/{MOVIE}"),
             ("get", "/api/me/watchlist"), ("delete", "/api/me/watchlist/1")]  # fmt: skip
    for method, path in calls:
        assert getattr(anonymous, method)(path).status_code == 401
    fresh = new_client()
    register(fresh, mail)
    res = fresh.put(f"/api/me/watched/{MOVIE}")
    assert res.status_code == 409 and res.json()["error"]["code"] == "ONBOARDING_REQUIRED"
    no_origin = client.put(f"/api/me/watched/{MOVIE}", headers={"Origin": ""})
    assert no_origin.status_code == 403 and no_origin.json()["error"]["code"] == "CSRF_REJECTED"
    plain = client.put(
        f"/api/me/watched/{MOVIE}/rating",
        content=json.dumps({"rating": 4}),
        headers={"Content-Type": "text/plain"},
    )
    assert plain.status_code == 415
    assert client.put("/api/me/watched/0").status_code == 422
    assert fake_tmdb.count(f"/movie/{MOVIE}") == 0


def test_detail_home_and_lists_show_the_same_record(client, fake_tmdb):
    film(fake_tmdb, MOVIE, 2)
    watch(client)
    rate(client, 4.5)
    bookmark(client, 2)
    detail = client.get(f"/api/movies/{MOVIE}").json()
    assert (detail["watched"], detail["bookmarked"], detail["personal_rating"]) == (
        True, False, 4.5
    )  # fmt: skip
    results = [movie_detail(MOVIE, genre_ids=[878]), movie_detail(2, genre_ids=[18])]
    page = {"page": 1, "total_pages": 1, "total_results": 2, "results": results}
    fake_tmdb.route("/movie/popular", page)
    fake_tmdb.route("/movie/top_rated", page)
    popular = client.get("/api/home/sections/popular").json()["items"]
    flags = {m["id"]: (m["watched"], m["bookmarked"], m["personal_rating"]) for m in popular}
    assert flags == {MOVIE: (True, False, 4.5), 2: (False, True, None)}
    classics = client.get("/api/home/sections/classics").json()["items"]
    assert [m["id"] for m in classics] == [2]  # watched movie excluded
    archive = client.get("/api/me/watched").json()["items"][0]
    assert archive["record"] == watch(client).json()


# --- R1: lock-time results survive changes made right after the lock is released --------


def watched_row(uid: str, movie_id: int, number: int) -> UserMovieRecord:
    at = "2026-12-10T02:00:00.000000Z"
    return UserMovieRecord(
        user_id=uid, movie_id=movie_id, status="watched", ticket_id=str(uuid.uuid4()),
        ticket_number=number, watched_at=at, watched_date="2026-12-10", updated_at=at,
    )  # fmt: skip


def bookmark_row(uid: str, movie_id: int) -> UserMovieRecord:
    at = "2026-12-10T02:00:00.000000Z"
    return UserMovieRecord(
        user_id=uid, movie_id=movie_id, status="bookmarked", bookmarked_at=at, updated_at=at
    )


@contextmanager
def race(monkeypatch, before, after):
    """Forces one interleaving with a competing request.

    `before(db)` commits while the request is outside the lock (after its first check and
    the TMDB fetch); `after(db)` commits right after the request's first rollback under the
    write lock, i.e. the moment the lock is released on the "already there" branch.
    """
    real_snapshot, real_lock = records_service._snapshot, records_service._locked_user
    armed = []

    def snapshot(db, movie_id):
        snap = real_snapshot(db, movie_id)
        with SessionLocal() as other:
            write_movie_snapshot(other, snap)
            other.add(before())
            other.commit()
        return snap

    def locked(db, uid):
        owner = real_lock(db, uid)
        armed.append(True)
        return owner

    def on_rollback(session):
        if armed:
            armed.clear()
            with SessionLocal() as other:
                after(other)
                other.commit()

    monkeypatch.setattr(records_service, "_snapshot", snapshot)
    monkeypatch.setattr(records_service, "_locked_user", locked)
    event.listen(Session, "after_rollback", on_rollback)
    try:
        yield
    finally:
        event.remove(Session, "after_rollback", on_rollback)


def delete_rows(db):
    db.execute(UserMovieRecord.__table__.delete())


def test_watch_race_returns_the_locked_ticket_even_if_deleted_after_unlock(
    client, fake_tmdb, monkeypatch
):
    film(fake_tmdb, MOVIE)
    uid = user_id(client)
    competing = watched_row(uid, MOVIE, 7)
    ticket_id = competing.ticket_id
    with race(monkeypatch, lambda: competing, delete_rows):
        res = watch(client)
    assert res.status_code == 200
    body = res.json()
    assert (body["ticket_id"], body["ticket_number"], body["watched"]) == (
        ticket_id,
        "000007",
        True,
    )
    assert row(uid) is None and next_no(uid) == 1  # deleted after unlock; no ticket issued


def to_watched(db):
    db.execute(
        update(UserMovieRecord).values(
            status="watched", bookmarked_at=None, ticket_id=str(uuid.uuid4()), ticket_number=9,
            watched_at="2026-12-10T03:00:00.000000Z", watched_date="2026-12-10",
        )
    )  # fmt: skip


@pytest.mark.parametrize(
    ("found", "after", "status", "bookmarked"),
    [("bookmarked", delete_rows, 200, True), ("bookmarked", to_watched, 200, True),
     ("watched", delete_rows, 409, None)],
    ids=["bookmark-deleted", "bookmark-watched", "watched-deleted"],
)  # fmt: skip
def test_watchlist_race_answers_with_the_locked_state(
    client, fake_tmdb, monkeypatch, found, after, status, bookmarked
):
    film(fake_tmdb, MOVIE)
    uid = user_id(client)
    competing = bookmark_row(uid, MOVIE) if found == "bookmarked" else watched_row(uid, MOVIE, 3)
    with race(monkeypatch, lambda: competing, after):
        res = bookmark(client)
    assert res.status_code == status
    if status == 200:
        assert res.json()["bookmarked"] is bookmarked and res.json()["watched"] is False
    else:
        assert res.json()["error"]["code"] == "ALREADY_WATCHED"


def test_watched_at_and_date_come_from_one_instant(client, fake_tmdb, monkeypatch):
    film(fake_tmdb, MOVIE)
    uid = user_id(client)
    edge = datetime(2026, 12, 10, 14, 59, 59, 999999, tzinfo=UTC)  # 23:59:59.999999 KST
    assert clock_module.kst_date(edge) == "2026-12-10"
    assert clock_module.kst_date(edge + timedelta(microseconds=1)) == "2026-12-11"
    # every clock read flips across KST midnight: two reads can never agree on the day
    ticks = itertools.cycle([edge, edge + timedelta(microseconds=1)])
    monkeypatch.setattr(clock_module, "now", lambda: next(ticks))
    body = watch(client).json()
    rec = row(uid)
    assert body["watched_date"] == rec.watched_date
    assert rec.watched_date == clock_module.kst_date(clock_module.from_db(rec.watched_at))
    assert rec.watched_at[:10] == "2026-12-10" and len(rec.watched_date) == 10  # formats kept
