"""FGL-11-B-R2: unfinished first-run windows (DATE-01..07), new favorites of an artist that
was already resolved (REL-01..08) and the stop request right before a write (STOP-R2-01..07).

Caps are lowered to 2 so a run stays partial; stop requests are tripped from wrappers or
fake TMDB responses (Events), never from sleeps."""
# ruff: noqa: F811 - the jdb / cap fixtures are imported from the batch test modules

from sqlalchemy import delete, select

from app.core.cache import cache
from app.jobs import release_notifications as job
from app.models import BatchState, FavoriteArtist, Notification
from tests.test_batch_r1 import (
    Stopper,
    assert_interrupted,
    cap,  # noqa: F401 - fixture
    directors,
    run_until_done,
)
from tests.test_notification_batch import (
    TODAY,
    detail,
    films,
    jdb,  # noqa: F401 - fixture
    kr,
    release,
    utc,
)

NEXT = "2026-12-11"


def state_rows(jdb) -> dict[str, str | None]:
    with jdb.Session() as db:
        return {s.job_name: s.last_success_date for s in db.scalars(select(BatchState))}


def kind_rows(jdb, kind: str) -> list[str]:
    return sorted(n for n in state_rows(jdb) if n.startswith(f"{job.JOB}:{kind}:"))


def unfan(jdb, uid: str, pid: int) -> None:
    with jdb.Session() as db:
        db.execute(
            delete(FavoriteArtist).where(
                FavoriteArtist.user_id == uid, FavoriteArtist.person_id == pid
            )
        )
        db.commit()


def bookmarks(jdb, fake, uid: str, days: dict[int, str]) -> None:
    for mid, day in days.items():
        jdb.bookmark(uid, mid)
        release(fake, mid, kr(day))


# --- DATE: the first run's window survives until it is done ------------------------------


def test_date01_unfinished_first_run_resumes_on_the_same_day(jdb, fake_tmdb, cap):
    cap(2)
    uid = jdb.user()
    bookmarks(jdb, fake_tmdb, uid, dict.fromkeys((8001, 8002, 8003), TODAY))
    results = run_until_done(jdb)
    assert [r.window for r in results] == [(TODAY, TODAY)] * len(results) and len(results) == 2
    assert set(jdb.reasons()) == {(uid, m) for m in (8001, 8002, 8003)}


def test_date02_date05_next_day_still_covers_the_unfinished_first_day(jdb, fake_tmdb, cap, clock):
    cap(2)
    uid = jdb.user()
    bookmarks(jdb, fake_tmdb, uid, dict.fromkeys((8101, 8102, 8103, 8104), TODAY))
    assert jdb.run().status == "incomplete"
    clock.advance(days=1)
    results = run_until_done(jdb, target=NEXT)  # DATE-05: no checkpoint before the end
    assert results[0].window == (TODAY, NEXT)
    assert set(jdb.reasons()) == {(uid, m) for m in (8101, 8102, 8103, 8104)}
    assert jdb.state().last_success_date == NEXT


def test_date03_restart_recovers_the_unfinished_first_day(jdb, fake_tmdb, cap, clock):
    cap(2)
    uid = jdb.user()
    bookmarks(jdb, fake_tmdb, uid, dict.fromkeys((8201, 8202, 8203), TODAY))
    assert jdb.run().status == "incomplete"
    cache.clear()  # process restart: memory is gone, only the DB remains
    jdb.engine.dispose()
    clock.advance(days=1)
    results = run_until_done(jdb, target=NEXT)
    assert results[0].window == (TODAY, NEXT)
    assert set(jdb.reasons()) == {(uid, m) for m in (8201, 8202, 8203)}


def test_date04_several_missed_days_after_an_unfinished_first_run(jdb, fake_tmdb, cap, clock):
    cap(2)
    uid = jdb.user()
    days = {8301: TODAY, 8302: NEXT, 8303: "2026-12-12", 8304: "2026-12-13"}
    bookmarks(jdb, fake_tmdb, uid, days | {8305: "2026-12-09", 8306: "2027-01-01"})
    assert jdb.run().status == "incomplete"
    clock.advance(days=3)
    results = run_until_done(jdb, target="2026-12-13")
    assert results[0].window == (TODAY, "2026-12-13")
    assert set(jdb.reasons()) == {(uid, m) for m in days}  # 12-09 was before the first day


def test_date06_finished_run_clears_the_unfinished_window(jdb, fake_tmdb, cap, clock):
    cap(2)
    uid = jdb.user()
    bookmarks(jdb, fake_tmdb, uid, dict.fromkeys((8401, 8402, 8403), "2027-01-01"))
    assert jdb.run().status == "incomplete"
    assert set(state_rows(jdb)) - {job.JOB}  # progress kept between the runs
    clock.advance(days=1)
    run_until_done(jdb, target=NEXT)
    assert state_rows(jdb) == {job.JOB: NEXT}  # one transaction: checkpoint in, rest out


def test_date07_runs_after_a_checkpoint_keep_their_window(jdb, fake_tmdb, cap):
    cap(2)
    jdb.checkpoint("2026-12-08")
    uid = jdb.user()
    released = {8501: "2026-12-08", 8502: "2026-12-09", 8503: TODAY}
    bookmarks(jdb, fake_tmdb, uid, released | dict.fromkeys((8491, 8492), "2027-01-01"))
    first = jdb.run()
    assert (first.status, first.window) == ("incomplete", ("2026-12-08", TODAY))
    progress = set(state_rows(jdb)) - {job.JOB}
    assert progress and all(n.startswith(f"{job.JOB}:movie:") for n in progress)
    run_until_done(jdb)
    assert set(jdb.reasons()) == {(uid, m) for m in (8501, 8502, 8503)}


# --- REL: an artist already resolved for the target gets a new fan --------------------------


def resolved_artist(jdb, fake, cap) -> tuple[str, str]:
    """Run 1 stays partial (capped bookmarks) but resolves artist 811 for user a.
    Returns (a, notification id of (a, 8110))."""
    cap(2)
    a = jdb.user()
    jdb.fan(a, 811)
    films(fake, 811, crew=((8110, "Director"),))
    detail(fake, 8110)
    release(fake, 8110, kr(TODAY))
    bookmarks(jdb, fake, a, dict.fromkeys((8201, 8202), "2027-01-01"))  # sorted after 8110
    assert jdb.run().status == "incomplete"
    assert kind_rows(jdb, "person")  # 811 is recorded as resolved
    return a, jdb.rows()[(a, 8110)].id


def test_rel01_rel02_rel03_new_fan_of_a_resolved_artist_is_notified(jdb, fake_tmdb, cap):
    a, first = resolved_artist(jdb, fake_tmdb, cap)
    before = jdb.rows()[(a, 8110)]
    b = jdb.user()
    jdb.fan(b, 811, "2026-12-10T00:00")  # same day, before the release day ends
    run_until_done(jdb)
    assert jdb.reasons()[(b, 8110)] == (1, 0)  # REL-01
    after = jdb.rows()[(a, 8110)]
    assert (after.id, after.created_at, jdb.reasons()[(a, 8110)]) == (  # REL-02
        first,
        before.created_at,
        (1, 0),
    )
    assert {k for k in jdb.reasons() if k[0] == b} == {(b, 8110)}  # REL-03
    assert fake_tmdb.count("/person/811/movie_credits") == 2  # refetched once for b


def test_rel04_removed_favorite_gets_nothing(jdb, fake_tmdb, cap):
    cap(1)
    a, b = jdb.user(), jdb.user()
    for uid in (a, b):
        jdb.fan(uid, 821)
    films(fake_tmdb, 821, crew=((8210, "Director"), (8220, "Director")))
    for mid in (8210, 8220):
        detail(fake_tmdb, mid)
        release(fake_tmdb, mid, kr(TODAY))
    assert jdb.run().status == "incomplete"  # 8220 capped
    unfan(jdb, b, 821)
    run_until_done(jdb)
    assert set(jdb.reasons()) == {(a, 8210), (b, 8210), (a, 8220)}


def test_rel05_re_registered_favorite_counts_from_its_new_date(jdb, fake_tmdb, cap):
    a, _ = resolved_artist(jdb, fake_tmdb, cap)
    b = jdb.user()
    jdb.fan(b, 811)  # 12-01: would count ...
    unfan(jdb, b, 811)
    jdb.fan(b, 811, "2026-12-11T00:00")  # ... but the current one is after the release day
    run_until_done(jdb)
    assert set(jdb.reasons()) == {(a, 8110)}


def test_rel06_unchanged_favorites_reuse_the_resolved_artist(jdb, fake_tmdb, cap):
    resolved_artist(jdb, fake_tmdb, cap)
    run_until_done(jdb)
    assert fake_tmdb.count("/person/811/movie_credits") == 1


def test_rel07_new_artist_reason_merges_and_keeps_read_state(jdb, fake_tmdb, cap):
    cap(2)
    a, b = jdb.user(), jdb.user()
    jdb.fan(b, 811)
    films(fake_tmdb, 811, crew=((8110, "Director"),))
    detail(fake_tmdb, 8110)
    jdb.bookmark(a, 8110)
    release(fake_tmdb, 8110, kr(TODAY))
    bookmarks(jdb, fake_tmdb, a, dict.fromkeys((8201, 8202), "2027-01-01"))
    assert jdb.run().status == "incomplete"
    first = jdb.rows()[(a, 8110)]
    with jdb.Session() as db:
        db.get(Notification, first.id).read_at = utc("2026-12-10T04:00")
        db.commit()
    jdb.fan(a, 811)
    run_until_done(jdb)
    merged = jdb.rows()[(a, 8110)]
    assert (merged.artist_reason, merged.watchlist_reason) == (1, 1)
    assert (merged.id, merged.created_at) == (first.id, first.created_at)
    assert merged.read_at == utc("2026-12-10T04:00")


def test_rel08_small_cap_still_reaches_every_new_fan(jdb, fake_tmdb, cap):
    cap(2)
    a, b = jdb.user(), jdb.user()
    pids = (831, 832, 833, 834)
    directors(jdb, fake_tmdb, a, pids)
    assert jdb.run().status == "incomplete"
    for pid in pids:
        jdb.fan(b, pid)
    run_until_done(jdb)
    assert set(jdb.reasons()) == {(u, pid * 10) for u in (a, b) for pid in pids}


# --- STOP-R2: a stop request right before a write --------------------------------------------


def stop_before_progress(monkeypatch, stop: Stopper, kind: str) -> None:
    """The stop request lands just before a progress write of this kind starts."""
    real = job.mark_progress

    def mark(*args, **kwargs):
        if args[2] == kind:
            stop.flag.set()
        return real(*args, **kwargs)

    monkeypatch.setattr(job, "mark_progress", mark)


def test_stop_r2_01_r2_06_stop_after_process_keeps_the_checkpoint(jdb, fake_tmdb, monkeypatch):
    stop = Stopper()
    uid = jdb.user()
    jdb.bookmark(uid, 8601)
    release(fake_tmdb, 8601, kr(TODAY))
    real = job._process

    def process(*args):
        complete = real(*args)
        stop.flag.set()  # shutdown requested between the last write and the checkpoint
        return complete

    monkeypatch.setattr(job, "_process", process)
    assert_interrupted(jdb, job.run(stop=stop))
    created = jdb.rows()[(uid, 8601)].created_at
    monkeypatch.setattr(job, "_process", real)
    assert jdb.run().status == "done"  # STOP-R2-06: restart finishes, no duplicate
    assert jdb.rows()[(uid, 8601)].created_at == created and len(jdb.rows()) == 1


def test_stop_r2_02_r2_04_r2_05_stop_before_person_progress(jdb, fake_tmdb, cap, monkeypatch):
    cap(2)
    uid = jdb.user()
    pids = (841, 842, 843, 844, 845)
    directors(jdb, fake_tmdb, uid, pids)
    assert jdb.run().status == "incomplete"
    kept = kind_rows(jdb, "person")
    assert len(kept) == 2
    stop = Stopper()
    stop_before_progress(monkeypatch, stop, "person")
    assert_interrupted(jdb, job.run(stop=stop))  # STOP-R2-05: lease freed
    assert kind_rows(jdb, "person") == kept  # STOP-R2-02 nothing new, STOP-R2-04 kept
    run_until_done(jdb)  # STOP-R2-06
    assert set(jdb.reasons()) == {(uid, pid * 10) for pid in pids}


def test_stop_r2_03_stop_before_movie_progress(jdb, fake_tmdb, monkeypatch):
    uid = jdb.user()
    bookmarks(jdb, fake_tmdb, uid, dict.fromkeys((8701, 8702), "2027-01-01"))
    stop = Stopper()
    stop_before_progress(monkeypatch, stop, "movie")
    assert_interrupted(jdb, job.run(stop=stop))
    assert kind_rows(jdb, "movie") == []


def test_stop_r2_07_without_a_stop_request_the_run_finishes(jdb, fake_tmdb, monkeypatch):
    uid = jdb.user()
    bookmarks(jdb, fake_tmdb, uid, {8801: "2027-01-01", 8802: TODAY})
    stop = Stopper()  # never tripped
    stop_before_progress(monkeypatch, Stopper(), "other")
    assert job.run(stop=stop).status == "done"
    assert state_rows(jdb) == {job.JOB: TODAY} and set(jdb.reasons()) == {(uid, 8802)}
