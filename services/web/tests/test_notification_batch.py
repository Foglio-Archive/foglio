"""FGL-11: who gets a release notification and how rows merge (03 §10, 04 §4.5). B-01..B-20.

The batch runs on its own fresh file DB per test (job module's SessionLocal is swapped),
so relations stored by other tests never become targets.
"""

import uuid
from datetime import datetime

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import sessionmaker

from app.core import clock as clock_module
from app.jobs import release_notifications as job
from app.models import (
    BatchState,
    FavoriteArtist,
    Movie,
    Notification,
    Person,
    User,
    UserMovieRecord,
)
from tests.test_home import credits
from tests.test_movies import movie_detail

TODAY = "2026-12-10"  # FakeClock: 2026-12-10T03:00Z = 12:00 KST


def utc(text: str) -> str:
    """'2026-12-01T00:00' (UTC) -> DB timestamp."""
    return clock_module.to_db(datetime.fromisoformat(text + "+00:00"))


class JobDb:
    def __init__(self, engine) -> None:
        self.engine = engine
        self.Session = sessionmaker(bind=engine, expire_on_commit=False)

    def add(self, *objs) -> None:
        with self.Session() as db:
            for obj in objs:
                db.merge(obj)
                db.flush()
            db.commit()

    def user(self) -> str:
        uid = str(uuid.uuid4())
        now = utc("2026-01-01T00:00")
        self.add(User(id=uid, email=f"{uid}@example.com", password_hash="x", nickname="테스터",
                      onboarding_completed=1, created_at=now, updated_at=now))  # fmt: skip
        return uid

    def movie(self, mid: int, title: str | None = None) -> None:
        self.add(Movie(id=mid, title=title or f"영화 {mid}", original_title="x", vote_count=0,
                       metadata_updated_at=utc("2026-01-01T00:00")))  # fmt: skip

    def bookmark(self, uid: str, mid: int, at: str = "2026-12-01T00:00") -> None:
        with self.Session() as db:
            if db.get(Movie, mid) is None:
                db.add(Movie(id=mid, title=f"영화 {mid}", original_title="x", vote_count=0,
                             metadata_updated_at=utc("2026-01-01T00:00")))  # fmt: skip
                db.flush()
            db.add(UserMovieRecord(user_id=uid, movie_id=mid, status="bookmarked",
                                   bookmarked_at=utc(at), updated_at=utc(at)))  # fmt: skip
            db.commit()

    def fan(self, uid: str, pid: int, at: str = "2026-12-01T00:00") -> None:
        with self.Session() as db:
            if db.get(Person, pid) is None:
                db.add(Person(id=pid, name=f"인물 {pid}", metadata_updated_at=utc(at)))
                db.flush()
            db.add(FavoriteArtist(user_id=uid, person_id=pid, added_at=utc(at)))
            db.commit()

    def rows(self) -> dict[tuple[str, int], Notification]:
        with self.Session() as db:
            return {(n.user_id, n.movie_id): n for n in db.scalars(select(Notification))}

    def reasons(self) -> dict[tuple[str, int], tuple[int, int]]:
        return {k: (n.artist_reason, n.watchlist_reason) for k, n in self.rows().items()}

    def state(self) -> BatchState | None:
        with self.Session() as db:
            return db.get(BatchState, job.JOB)

    def checkpoint(self, day: str | None) -> None:
        self.add(BatchState(job_name=job.JOB, last_success_date=day,
                            updated_at=utc("2026-01-01T00:00")))  # fmt: skip

    def run(self, target=None):
        return job.run(target)


@pytest.fixture
def jdb(migrated_engine, monkeypatch, fake_tmdb) -> JobDb:
    jobdb = JobDb(migrated_engine)
    monkeypatch.setattr(job, "SessionLocal", jobdb.Session)
    return jobdb


def kr(day: str, type_: int = 3, country: str = "KR") -> dict:
    return {"iso_3166_1": country,
            "release_dates": [{"type": type_, "release_date": f"{day}T00:00:00.000Z",
                               "certification": ""}]}  # fmt: skip


def release(fake, mid: int, *countries) -> None:
    fake.route(f"/movie/{mid}/release_dates", {"id": mid, "results": list(countries)})


def films(fake, pid: int, cast=(), crew=()) -> None:
    fake.route(f"/person/{pid}/movie_credits", credits(cast=cast, crew=crew))


def detail(fake, mid: int, **over) -> None:
    """Routes a snapshot fetch needs for a movie that is not stored yet."""
    fake.route(f"/movie/{mid}", movie_detail(mid, **over))


# --- targets --------------------------------------------------------------------------------


def test_b01_watchlist_movie_released_in_kr(jdb, fake_tmdb):
    uid = jdb.user()
    jdb.bookmark(uid, 101)
    release(fake_tmdb, 101, kr(TODAY))
    result = jdb.run()
    assert (result.status, result.window) == ("done", (TODAY, TODAY))
    assert jdb.reasons() == {(uid, 101): (0, 1)}
    row = jdb.rows()[(uid, 101)]
    assert (row.created_at, row.read_at) == (utc("2026-12-10T03:00"), None)
    assert jdb.state().last_success_date == TODAY and jdb.state().lease_token is None


def test_b02_favorite_directors_new_film_with_snapshot(jdb, fake_tmdb):
    uid = jdb.user()
    jdb.fan(uid, 525)
    films(fake_tmdb, 525, crew=((201, "Director"),))
    release(fake_tmdb, 201, kr(TODAY))
    detail(fake_tmdb, 201, title="새 영화")
    assert jdb.run().status == "done"
    assert jdb.reasons() == {(uid, 201): (1, 0)}
    with jdb.Session() as db:
        assert db.get(Movie, 201).title == "새 영화"  # snapshot stored for title / poster


def test_b03_favorite_actors_new_film(jdb, fake_tmdb):
    uid = jdb.user()
    jdb.fan(uid, 600)
    films(fake_tmdb, 600, cast=(301,))
    release(fake_tmdb, 301, kr(TODAY))
    detail(fake_tmdb, 301)
    assert jdb.run().status == "done"
    assert jdb.reasons() == {(uid, 301): (1, 0)}


def test_b04_both_reasons_make_one_notification(jdb, fake_tmdb):
    uid = jdb.user()
    jdb.bookmark(uid, 401)
    jdb.fan(uid, 525)
    films(fake_tmdb, 525, crew=((401, "Director"),))
    release(fake_tmdb, 401, kr(TODAY))
    jdb.run()
    assert jdb.reasons() == {(uid, 401): (1, 1)}


def test_b05_several_artists_in_one_movie_one_notification(jdb, fake_tmdb):
    uid = jdb.user()
    for pid in (525, 600, 601):
        jdb.fan(uid, pid)
        films(fake_tmdb, pid, cast=(501,), crew=((501, "Director"),))
    release(fake_tmdb, 501, kr(TODAY))
    detail(fake_tmdb, 501)
    result = jdb.run()
    assert jdb.reasons() == {(uid, 501): (1, 0)}
    assert result.stats["created"] == 1 and fake_tmdb.count("/person/525/movie_credits") == 1


def test_b06_b07_b08_b09_only_kr_theatrical_release_today_counts(jdb, fake_tmdb):
    uid = jdb.user()
    for mid in (601, 602, 603, 604, 605, 606):
        jdb.bookmark(uid, mid)
    release(fake_tmdb, 601, kr(TODAY, country="US"))  # abroad only
    release(fake_tmdb, 602, kr(TODAY, type_=2), kr(TODAY, type_=4))  # limited / digital
    release(fake_tmdb, 603, kr("2026-12-11"))  # future
    release(fake_tmdb, 604)  # no release info at all
    fake_tmdb.route("/movie/605/release_dates", {"id": 605, "results": [kr(TODAY)]})  # control
    release(fake_tmdb, 606, kr("2026-12-24"), kr(TODAY, type_=1))  # premiere only today
    result = jdb.run()
    assert jdb.reasons() == {(uid, 605): (0, 1)}
    assert result.status == "done"  # "no KR date" is a confirmed answer, not a failure


def test_b10_b11_registration_day_rules(jdb, fake_tmdb):
    jdb.checkpoint("2026-12-08")  # window 12-08 .. 12-10
    uid = jdb.user()
    release(fake_tmdb, 701, kr("2026-12-09"))
    jdb.bookmark(uid, 701, "2026-12-09T15:30")  # 12-10 00:30 KST: after the 12-09 release
    release(fake_tmdb, 702, kr("2026-12-09"))
    jdb.bookmark(uid, 702, "2026-12-09T14:30")  # 12-09 23:30 KST: same KST day -> allowed
    release(fake_tmdb, 703, kr("2026-12-09"))
    jdb.bookmark(uid, 703, "2026-12-08T00:00")  # before
    jdb.fan(uid, 525, "2026-12-10T00:00")  # 12-10 KST: after the 12-09 release of 704
    films(fake_tmdb, 525, crew=((704, "Director"),))
    release(fake_tmdb, 704, kr("2026-12-09"))
    detail(fake_tmdb, 704)
    result = jdb.run()
    assert result.window == ("2026-12-08", TODAY)
    assert set(jdb.reasons()) == {(uid, 702), (uid, 703)}
    with jdb.Session() as db:
        assert db.get(Movie, 704) is None  # nobody qualified: no snapshot written either


def test_b12_unbookmarked_while_the_batch_runs(jdb, fake_tmdb):
    uid, keep = jdb.user(), jdb.user()
    jdb.bookmark(uid, 801)
    jdb.bookmark(keep, 801)

    def unbookmark(_):
        with jdb.Session() as db:
            db.execute(delete(UserMovieRecord).where(UserMovieRecord.user_id == uid))
            db.commit()
        return {"id": 801, "results": [kr(TODAY)]}

    fake_tmdb.route("/movie/801/release_dates", unbookmark)
    jdb.run()
    assert set(jdb.reasons()) == {(keep, 801)}


def test_b13_unfavorited_while_the_batch_runs(jdb, fake_tmdb):
    uid = jdb.user()
    jdb.fan(uid, 525)
    films(fake_tmdb, 525, crew=((802, "Director"),))
    detail(fake_tmdb, 802)

    def unfavorite(_):
        with jdb.Session() as db:
            db.execute(delete(FavoriteArtist))
            db.commit()
        return {"id": 802, "results": [kr(TODAY)]}

    fake_tmdb.route("/movie/802/release_dates", unfavorite)
    assert jdb.run().status == "done"
    assert jdb.reasons() == {}


def test_b14_recommendation_quality_filter_is_not_applied(jdb, fake_tmdb):
    uid = jdb.user()
    jdb.fan(uid, 525)
    films(fake_tmdb, 525, crew=((901, "Director"),))
    release(fake_tmdb, 901, kr(TODAY))
    detail(fake_tmdb, 901, vote_count=0, vote_average=0, poster_path=None, overview="")
    jdb.run()
    assert jdb.reasons() == {(uid, 901): (1, 0)}


def test_b15_lookups_are_shared_between_users(jdb, fake_tmdb):
    users = [jdb.user() for _ in range(3)]
    for uid in users:
        jdb.bookmark(uid, 1001)
        jdb.fan(uid, 525)
    films(fake_tmdb, 525, crew=((1002, "Director"),))
    release(fake_tmdb, 1001, kr(TODAY))
    release(fake_tmdb, 1002, kr(TODAY))
    detail(fake_tmdb, 1002)
    jdb.run()
    assert len(jdb.rows()) == 6
    assert fake_tmdb.count("/person/525/movie_credits") == 1
    assert fake_tmdb.count("/movie/1001/release_dates") == 1
    # one fresh lookup by the batch + one by the snapshot of the (unstored) artist film
    assert fake_tmdb.count("/movie/1002/release_dates") == 2
    assert fake_tmdb.count("/movie/1002") == 1


def test_b16_rerun_creates_no_duplicates(jdb, fake_tmdb, clock):
    uid = jdb.user()
    jdb.bookmark(uid, 1101)
    release(fake_tmdb, 1101, kr(TODAY))
    assert jdb.run().status == "done"
    assert jdb.run().status == "already_done"
    clock.advance(days=1)  # next day re-checks 12-10 (last success) .. 12-11
    result = jdb.run()
    assert (result.status, result.window) == ("done", (TODAY, "2026-12-11"))
    assert len(jdb.rows()) == 1 and result.stats["already_notified"] == 1
    assert fake_tmdb.count("/movie/1101/release_dates") == 1  # satisfied: not looked up again


def test_b17_b18_new_reason_merges_and_keeps_state(jdb, fake_tmdb, clock):
    uid = jdb.user()
    jdb.bookmark(uid, 1201)
    release(fake_tmdb, 1201, kr(TODAY))
    jdb.run()
    first = jdb.rows()[(uid, 1201)]
    with jdb.Session() as db:
        db.get(Notification, first.id).read_at = utc("2026-12-10T04:00")
        db.commit()
    jdb.fan(uid, 525, "2026-12-10T05:00")  # 14:00 KST, the release day itself
    films(fake_tmdb, 525, cast=(1201,))
    clock.advance(days=1)
    jdb.run()
    merged = jdb.rows()[(uid, 1201)]
    assert (merged.artist_reason, merged.watchlist_reason) == (1, 1)
    assert (merged.id, merged.created_at) == (first.id, first.created_at)
    assert merged.read_at == utc("2026-12-10T04:00")  # stays read


def test_b17_lost_reason_is_kept_when_another_is_added(jdb, fake_tmdb, clock):
    """OR merge, not overwrite: the watchlist reason stays after the bookmark became a
    ticket, while a later run adds the artist reason."""
    uid = jdb.user()
    jdb.bookmark(uid, 1251)
    release(fake_tmdb, 1251, kr(TODAY))
    jdb.run()
    with jdb.Session() as db:
        db.execute(delete(UserMovieRecord).where(UserMovieRecord.movie_id == 1251))
        db.commit()
    jdb.fan(uid, 525, "2026-12-10T05:00")
    films(fake_tmdb, 525, crew=((1251, "Director"),))
    jdb.fan(uid, 526)  # and the reverse: an artist notification, then only a bookmark
    films(fake_tmdb, 526, cast=(1252,))
    release(fake_tmdb, 1252, kr(TODAY))
    detail(fake_tmdb, 1252)
    clock.advance(days=1)
    jdb.run()
    assert jdb.reasons() == {(uid, 1251): (1, 1), (uid, 1252): (1, 0)}
    with jdb.Session() as db:
        db.execute(delete(FavoriteArtist).where(FavoriteArtist.person_id == 526))
        db.commit()
    jdb.bookmark(uid, 1252, "2026-12-10T06:00")
    clock.advance(days=1)
    jdb.checkpoint(TODAY)  # re-check 12-10 again
    jdb.run()
    assert jdb.reasons() == {(uid, 1251): (1, 1), (uid, 1252): (1, 1)}


def test_relation_removed_during_snapshot_fetch_is_rechecked_under_the_lock(jdb, fake_tmdb):
    uid = jdb.user()
    jdb.fan(uid, 525)
    films(fake_tmdb, 525, crew=((1261, "Director"),))
    release(fake_tmdb, 1261, kr(TODAY))

    def unfavorite_then_answer(_):
        with jdb.Session() as db:
            db.execute(delete(FavoriteArtist))
            db.commit()
        return movie_detail(1261)

    fake_tmdb.route("/movie/1261", unfavorite_then_answer)
    assert jdb.run().status == "done"
    assert jdb.reasons() == {}
    with jdb.Session() as db:
        assert db.get(Movie, 1261) is None  # nobody left to notify: snapshot not stored


def test_b19_watched_before_release_gets_no_watchlist_notification(jdb, fake_tmdb):
    uid = jdb.user()
    jdb.bookmark(uid, 1301)
    with jdb.Session() as db:  # bookmark -> watched (as PUT /me/watched does)
        rec = db.get(UserMovieRecord, (uid, 1301))
        rec.status, rec.bookmarked_at = "watched", None
        rec.ticket_id, rec.ticket_number = str(uuid.uuid4()), 1
        rec.watched_at, rec.watched_date = utc("2026-12-09T00:00"), "2026-12-09"
        db.commit()
    release(fake_tmdb, 1301, kr(TODAY))
    jdb.run()
    assert jdb.reasons() == {}
    assert fake_tmdb.count("/movie/1301/release_dates") == 0  # not a target any more


def test_b20_other_crew_roles_do_not_count(jdb, fake_tmdb):
    uid = jdb.user()
    jdb.fan(uid, 525)
    films(fake_tmdb, 525, crew=((1401, "Writer"), (1402, "Producer")))
    release(fake_tmdb, 1401, kr(TODAY))
    assert jdb.run().status == "done"
    assert jdb.reasons() == {}
    assert fake_tmdb.count("/movie/1401/release_dates") == 0


def test_adult_and_missing_titles_are_skipped_not_failed(jdb, fake_tmdb):
    uid = jdb.user()
    jdb.fan(uid, 525)
    fake_tmdb.route("/person/525/movie_credits",
                    {"cast": [movie_detail(1501, adult=True)], "crew": []})  # fmt: skip
    jdb.fan(uid, 526)  # person deleted from TMDB (404)
    jdb.bookmark(uid, 1502)  # movie deleted from TMDB (404 on release_dates)
    assert jdb.run().status == "done"
    assert jdb.reasons() == {}


def test_end_to_end_through_the_api(mail, fake_tmdb):
    """Batch on the app DB, then the WF-16 API shows the result."""
    from app.core.db import SessionLocal
    from tests.conftest import onboarded_client
    from tests.test_movies import add_record, user_id

    with SessionLocal() as db:
        db.execute(delete(BatchState))
        db.commit()
    client = onboarded_client(mail)
    add_record(user_id(client), 1601, "bookmarked")
    release(fake_tmdb, 1601, kr(TODAY))
    assert job.run().status == "done"
    body = client.get("/api/me/notifications").json()
    assert body["unread_count"] == 1
    item = body["items"][0]
    assert (item["movie_id"], item["reasons"], item["message"]) == (
        1601, ["watchlist"], "관심 영화가 개봉했어요.")  # fmt: skip
