"""FGL-08: taste report (03 §7, WF-13) and its revision."""

import uuid

import pytest
from sqlalchemy import delete, event, update

from app.core.cache import cache
from app.core.db import SessionLocal, engine
from app.models import Movie, MovieCredit, MovieGenre, Person, UserGenre, UserMovieRecord
from tests.conftest import onboarded_client
from tests.test_movies import user_id
from tests.test_records import film, rate, watch

SF, DRAMA, ACTION, ROMANCE = 878, 18, 28, 10749
NOW = "2026-12-10T03:00:00.000000Z"


def seed(movie_id: int, *, runtime=120, genres=(), directors=(), actors=(), others=()) -> None:
    """Stored snapshot (replaces genres/credits: movie ids are shared across tests)."""
    with SessionLocal() as db:
        db.merge(Movie(id=movie_id, title=f"영화 {movie_id}", original_title=f"m{movie_id}",
                       runtime_minutes=runtime, vote_count=0, metadata_updated_at=NOW))  # fmt: skip
        for pid, name in (*directors, *actors, *others):
            db.merge(Person(id=pid, name=name, profile_path=f"/pf{pid}.jpg",
                            metadata_updated_at=NOW))  # fmt: skip
        db.flush()
        db.execute(delete(MovieGenre).where(MovieGenre.movie_id == movie_id))
        db.execute(delete(MovieCredit).where(MovieCredit.movie_id == movie_id))
        db.add_all(
            MovieGenre(movie_id=movie_id, genre_id=g, position=i) for i, g in enumerate(genres)
        )
        roles = [(p, "director", None) for p, _ in directors]
        roles += [(p, "actor", i) for i, (p, _) in enumerate(actors)]
        roles += [(p, "other", None) for p, _ in others]
        db.add_all(MovieCredit(movie_id=movie_id, person_id=p, role=r, cast_order=o)
                   for p, r, o in roles)  # fmt: skip
        db.commit()


def watched_on(uid: str, movie_id: int, date: str, rating_half=None, status="watched") -> None:
    at = f"{date}T00:00:00.000000Z"
    with SessionLocal() as db:
        if status == "watched":
            db.add(UserMovieRecord(
                user_id=uid, movie_id=movie_id, status="watched", ticket_id=str(uuid.uuid4()),
                ticket_number=movie_id, watched_at=at, watched_date=date,
                rating_half=rating_half, updated_at=at,
            ))  # fmt: skip
        else:
            db.add(UserMovieRecord(user_id=uid, movie_id=movie_id, status="bookmarked",
                                   bookmarked_at=at, updated_at=at))  # fmt: skip
        db.commit()


def report(client, query=""):
    res = client.get(f"/api/me/report{('?' + query) if query else ''}")
    assert res.status_code == 200, res.text
    return res.json()


@pytest.fixture
def client(mail, fake_tmdb):
    return onboarded_client(mail)


# --- statistics -----------------------------------------------------------------------------


def test_no_history_is_an_empty_report(client):
    body = report(client)
    assert body == {
        "year": None, "available_years": [], "revision": body["revision"], "watched_count": 0,
        "runtime_minutes": 0, "runtime_known_count": 0, "genre_count": 0,
        "genre_occurrences": 0, "genres": [], "monthly": [], "top_artists": [],
    }  # fmt: skip
    assert len(body["revision"]) == 64
    year = report(client, "year=2026")
    assert [m["count"] for m in year["monthly"]] == [0] * 12 and year["year"] == 2026


def test_genres_runtime_and_no_join_fan_out(client):
    uid = user_id(client)
    crew = {"directors": [(8190, "감독")], "actors": [(8191, "배우 1"), (8192, "배우 2")]}
    seed(8101, runtime=169, genres=(SF, DRAMA), **crew)  # 인터스텔라
    seed(8102, runtime=148, genres=(SF, ACTION), **crew)  # 인셉션
    seed(8103, runtime=None, genres=(SF, DRAMA), **crew)  # runtime unknown
    seed(8104, runtime=100, genres=(), **crew)  # genre unknown
    for movie_id in (8101, 8102, 8103, 8104):
        watched_on(uid, movie_id, "2026-03-01")
    body = report(client)
    assert (body["watched_count"], body["runtime_minutes"], body["runtime_known_count"]) == (
        4, 417, 3
    )  # fmt: skip
    assert (body["genre_count"], body["genre_occurrences"]) == (3, 6)
    assert body["genres"] == [
        {"id": SF, "name": "SF", "count": 3, "percentage": 50.0},
        {"id": DRAMA, "name": "드라마", "count": 2, "percentage": 33.33},
        {"id": ACTION, "name": "액션", "count": 1, "percentage": 16.67},
    ]


def test_genre_ties_are_by_id_and_percentages_use_occurrences(client):
    uid = user_id(client)
    seed(8111, genres=(ROMANCE, DRAMA, SF))
    watched_on(uid, 8111, "2026-01-01")
    genres = report(client)["genres"]
    pairs = [(g["id"], g["percentage"]) for g in genres]
    assert pairs == [(DRAMA, 33.33), (SF, 33.33), (ROMANCE, 33.33)]


def test_only_this_users_watched_rows_count(mail, client):
    uid = user_id(client)
    seed(8121, runtime=90, genres=(SF,), directors=[(8129, "감독")])
    seed(8122, runtime=80, genres=(DRAMA,), directors=[(8129, "감독")])
    watched_on(uid, 8121, "2026-05-05")
    watched_on(uid, 8122, "2026-05-06", status="bookmarked")
    other = onboarded_client(mail)
    watched_on(user_id(other), 8122, "2026-05-06")
    mine = report(client)
    assert (mine["watched_count"], mine["runtime_minutes"]) == (1, 90)
    assert [g["id"] for g in mine["genres"]] == [SF]
    assert [(a["id"], a["watched_count"]) for a in mine["top_artists"]] == [(8129, 1)]
    assert report(other)["watched_count"] == 1


def test_year_filter_months_and_available_years(client):
    uid = user_id(client)
    for movie_id, date in [(8131, "2025-12-31"), (8132, "2026-01-01"), (8133, "2026-02-15"),
                           (8134, "2026-12-31")]:  # fmt: skip
        seed(movie_id, runtime=100, genres=(SF,))
        watched_on(uid, movie_id, date)
    everything = report(client)
    assert everything["monthly"] == [
        {"month": "2025-12", "count": 1}, {"month": "2026-01", "count": 1},
        {"month": "2026-02", "count": 1}, {"month": "2026-12", "count": 1},
    ]  # fmt: skip
    y2026 = report(client, "year=2026")
    assert (y2026["year"], y2026["watched_count"], y2026["runtime_minutes"]) == (2026, 3, 300)
    assert [m["month"] for m in y2026["monthly"]] == [f"2026-{m:02d}" for m in range(1, 13)]
    assert [m["count"] for m in y2026["monthly"]] == [1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1]
    assert y2026["genres"][0]["count"] == 3
    y2025 = report(client, "year=2025")
    assert y2025["watched_count"] == 1 and y2025["monthly"][11]["count"] == 1
    empty = report(client, "year=2030")
    assert empty["watched_count"] == 0 and len(empty["monthly"]) == 12
    for body in (everything, y2026, y2025, empty):
        assert body["available_years"] == [2025, 2026]  # never narrowed by the year filter


def test_kst_year_boundary_through_the_watch_api(mail, fake_tmdb, clock):
    clock.t = clock.t.replace(month=12, day=31, hour=14, minute=59, second=59)
    c = onboarded_client(mail)
    film(fake_tmdb, 8141, 8142)
    assert watch(c, 8141).json()["watched_date"] == "2026-12-31"  # 23:59:59 KST
    clock.advance(seconds=1)
    assert watch(c, 8142).json()["watched_date"] == "2027-01-01"  # 00:00:00 KST
    assert [m["count"] for m in report(c, "year=2026")["monthly"]][11] == 1
    assert [m["count"] for m in report(c, "year=2027")["monthly"]][0] == 1
    assert report(c)["available_years"] == [2026, 2027]


@pytest.mark.parametrize("year", ["abc", "1899", "2101", "2026.5", ""])
def test_invalid_year_is_422(client, year):
    res = client.get(f"/api/me/report?year={year}")
    assert res.status_code == 422 and res.json()["error"]["code"] == "VALIDATION_ERROR"


def test_top_artists(client):
    uid = user_id(client)
    a, b1, b2, c, d, w = (8151, "가"), (8152, "나"), (8153, "나"), (8154, "다"), (8155, "라"), (
        8156, "마"
    )  # fmt: skip
    seed(8161, directors=[a], actors=[b2, c], others=[w])
    seed(8162, directors=[a, b2], actors=[b2, b1], others=[w])  # b2 directs and acts: once
    seed(8163, directors=[a], actors=[b1, c, d], others=[w])
    seed(8164, actors=[d])  # bookmarked only
    for movie_id in (8161, 8162, 8163):
        watched_on(uid, movie_id, "2026-06-01")
    watched_on(uid, 8164, "2026-06-01", status="bookmarked")
    top = report(client)["top_artists"]
    # a 3; b1 2, b2 2, c 2 (tie: name, then id); d 1; w only "other" roles: excluded
    assert [(t["id"], t["watched_count"]) for t in top] == [(8151, 3), (8152, 2), (8153, 2)]
    assert top[0] == {
        "id": 8151, "name": "가", "original_name": None,
        "profile_url": "https://image.tmdb.org/t/p/w185/pf8151.jpg",
        "roles": ["director"], "watched_count": 3,
    }  # fmt: skip
    assert top[2]["roles"] == ["director", "actor"]


def test_top_artists_ignore_favorites_and_follow_the_year(client):
    uid = user_id(client)
    seed(8171, directors=[(8175, "올해 감독")])
    seed(8172, directors=[(8176, "작년 감독")])
    seed(8173, directors=[(8176, "작년 감독")])
    watched_on(uid, 8171, "2026-01-10")
    watched_on(uid, 8172, "2025-01-10")
    watched_on(uid, 8173, "2025-02-10")
    assert [t["id"] for t in report(client)["top_artists"]] == [8176, 8175]
    assert [t["id"] for t in report(client, "year=2026")["top_artists"]] == [8175]
    assert len(report(client)["top_artists"]) == 2  # fewer than 3 candidates


def test_report_works_while_tmdb_is_down(client, fake_tmdb):
    uid = user_id(client)
    seed(8181, runtime=100, genres=(SF,), directors=[(8189, "감독")])
    watched_on(uid, 8181, "2026-07-01")
    cache.clear()
    fake_tmdb.route("/configuration", (503, {}))
    body = report(client)
    assert body["watched_count"] == 1
    assert body["top_artists"][0]["profile_url"] == "https://image.tmdb.org/t/p/w185/pf8189.jpg"


# --- revision -------------------------------------------------------------------------------


def test_revision_is_stable_and_scoped(mail, client):
    a = user_id(client)
    other = onboarded_client(mail)  # same subscriptions/genres, same watched data
    seed(8201, genres=(SF,))
    for uid in (a, user_id(other)):
        watched_on(uid, 8201, "2026-04-01", rating_half=8)
    first = report(client)["revision"]
    assert report(client)["revision"] == first
    assert report(other)["revision"] != first  # per user
    assert report(client, "year=2026")["revision"] not in (first, report(other, "year=2026"))
    assert report(client, "year=2025")["revision"] != report(client, "year=2026")["revision"]


def test_revision_follows_every_input(mail, client, fake_tmdb):
    film(fake_tmdb, 8211, 8212)
    rev = lambda: report(client)["revision"]  # noqa: E731
    initial = rev()
    watch(client, 8211)
    watched = rev()
    rate(client, 4.0, 8211)
    rated = rev()
    rate(client, 4.5, 8211)
    changed = rev()
    client.delete("/api/me/watched/8211/rating")
    cleared = rev()
    assert len({initial, watched, rated, changed}) == 4 and cleared != changed
    assert cleared == watched  # same inputs, same value
    client.put("/api/me/settings/providers", json={"provider_codes": ["wavve"]})
    providers = rev()
    with SessionLocal() as db:
        db.add(UserGenre(user_id=user_id(client), genre_id=ROMANCE))
        db.commit()
    genres = rev()
    with SessionLocal() as db:  # stored snapshot that feeds the statistics
        db.execute(update(Movie).where(Movie.id == 8211).values(runtime_minutes=1))
        db.commit()
    snapshot = rev()
    assert len({watched, providers, genres, snapshot}) == 4
    other = onboarded_client(mail)  # unrelated user's records
    watch(other, 8212)
    rate(other, 1.0, 8212)
    assert rev() == snapshot
    # (another user watching 8211 itself would refresh the shared 8211 snapshot, which
    # does change this user's statistics, so that one is expected to move the revision)
    client.delete("/api/me/watched/8211")
    assert rev() not in (snapshot, initial)  # preferences changed since the start


def test_report_and_revision_read_one_snapshot(client):
    """A write committed between the report's queries is invisible to the whole response."""
    uid = user_id(client)
    seed(8221, runtime=100, genres=(SF,), directors=[(8229, "감독")])
    seed(8222, runtime=50, genres=(DRAMA,), directors=[(8229, "감독")])
    watched_on(uid, 8221, "2026-08-01")
    before = report(client)
    armed = [True]

    def write_midway(_conn, _cursor, statement, *_args):
        if armed and "user_movie_records" in statement:
            armed.clear()
            watched_on(uid, 8222, "2026-08-02")  # another connection, committed

    event.listen(engine, "after_cursor_execute", write_midway)
    try:
        during = report(client)
    finally:
        event.remove(engine, "after_cursor_execute", write_midway)
    assert not armed  # the write did happen mid-request
    assert during == before  # counts, genres, artists and revision all pre-write
    after = report(client)
    assert after["watched_count"] == 2 and after["revision"] != before["revision"]
