"""FGL-11: batch lease, checkpoint, failure recovery and scheduler. L-01..L-20.

Concurrency uses real sessions on a file SQLite DB (separate connections, WAL)."""
# ruff: noqa: F811 - the jdb fixture is imported from test_notification_batch

import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.core import clock as clock_module
from app.core.config import settings
from app.jobs import release_notifications as job
from app.main import app
from app.models import Movie
from tests.test_notification_batch import (
    TODAY,
    detail,
    films,
    jdb,  # noqa: F401 - fixture
    kr,
    release,
    utc,
)


def acquire(jdb):
    with jdb.Session() as db:
        return job.acquire_lease(db)


# --- lease ----------------------------------------------------------------------------------


def test_l01_first_acquire(jdb):
    token, last = acquire(jdb)
    state = jdb.state()
    assert (state.lease_token, last) == (token, None)
    assert state.lease_until == utc("2026-12-10T03:10")  # now + 600 s


def test_l02_live_lease_blocks_and_l03_expired_lease_is_taken(jdb, clock):
    first, _ = acquire(jdb)
    assert acquire(jdb) is None
    clock.advance(seconds=599)
    assert acquire(jdb) is None
    clock.advance(seconds=2)
    second, _ = acquire(jdb)
    assert second != first and jdb.state().lease_token == second


def test_l04_concurrent_acquire_has_one_owner(jdb):
    n = 8
    barrier = threading.Barrier(n)

    def contend():
        barrier.wait()
        return acquire(jdb)

    with ThreadPoolExecutor(n) as pool:
        results = list(pool.map(lambda _: contend(), range(n)))
    owners = [r for r in results if r is not None]
    assert len(owners) == 1 and jdb.state().lease_token == owners[0][0]


def test_l05_renew_extends_own_lease(jdb, clock):
    token, _ = acquire(jdb)
    clock.advance(seconds=500)
    with jdb.Session() as db:
        job.renew_lease(db, token)
    assert jdb.state().lease_until == utc("2026-12-10T03:18:20")  # 03:08:20 + 600 s


def test_l06_wrong_or_expired_token_cannot_renew_or_release(jdb, clock):
    token, _ = acquire(jdb)
    with jdb.Session() as db:
        with pytest.raises(job.LeaseLost):
            job.renew_lease(db, "someone-else")
        assert job.release_lease(db, "someone-else") is False
    assert jdb.state().lease_token == token
    clock.advance(seconds=601)
    with jdb.Session() as db, pytest.raises(job.LeaseLost):
        job.renew_lease(db, token)  # an expired lease is never revived


def test_l07_expired_runner_cannot_write(jdb, fake_tmdb, clock):
    uid = jdb.user()
    jdb.bookmark(uid, 2001)

    def lose_the_lease(_):  # runner A stalls past its lease; runner B takes over
        clock.advance(seconds=601)
        assert acquire(jdb) is not None
        return {"id": 2001, "results": [kr(TODAY)]}

    fake_tmdb.route("/movie/2001/release_dates", lose_the_lease)
    result = jdb.run()
    assert result.status == "lease_lost"
    assert jdb.reasons() == {} and jdb.state().last_success_date is None


def test_l08_stale_runner_cannot_move_the_checkpoint(jdb, clock):
    stale, _ = acquire(jdb)
    clock.advance(seconds=601)
    fresh, _ = acquire(jdb)
    with jdb.Session() as db:
        assert job.release_lease(db, stale, TODAY) is False
    state = jdb.state()
    assert (state.last_success_date, state.lease_token) == (None, fresh)


# --- checkpoint and failures ----------------------------------------------------------------


def test_l09_success_moves_checkpoint_and_frees_the_lease(jdb, fake_tmdb):
    jdb.bookmark(jdb.user(), 2101)
    release(fake_tmdb, 2101, kr(TODAY))
    assert jdb.run().status == "done"
    state = jdb.state()
    assert (state.last_success_date, state.lease_token, state.lease_until) == (TODAY, None, None)


def test_l10_full_tmdb_outage_moves_nothing(jdb, fake_tmdb):
    uid = jdb.user()
    jdb.bookmark(uid, 2201)
    jdb.fan(uid, 525)
    fake_tmdb.route("/movie/2201/release_dates", (503, {}))
    fake_tmdb.route("/person/525/movie_credits", (503, {}))
    result = jdb.run()
    assert result.status == "incomplete"
    assert (result.stats["failed_persons"], result.stats["failed_releases"]) == (1, 1)
    assert jdb.reasons() == {}
    assert (jdb.state().last_success_date, jdb.state().lease_token) == (None, None)


def test_l11_l12_partial_failure_then_recovery(jdb, fake_tmdb, clock):
    uid = jdb.user()
    jdb.bookmark(uid, 2301)
    jdb.bookmark(uid, 2302)
    release(fake_tmdb, 2301, kr(TODAY))
    fake_tmdb.route("/movie/2302/release_dates", (500, {}))
    first = jdb.run()
    assert first.status == "incomplete" and set(jdb.reasons()) == {(uid, 2301)}
    assert jdb.state().last_success_date is None
    created = jdb.rows()[(uid, 2301)].created_at

    clock.advance(hours=1)  # retry after the outage
    release(fake_tmdb, 2302, kr(TODAY))
    second = jdb.run()
    assert second.status == "done" and jdb.state().last_success_date == TODAY
    assert set(jdb.reasons()) == {(uid, 2301), (uid, 2302)}
    assert jdb.rows()[(uid, 2301)].created_at == created
    assert fake_tmdb.count("/movie/2301/release_dates") == 1  # already notified: skipped


def test_snapshot_failure_counts_as_unresolved(jdb, fake_tmdb):
    uid = jdb.user()
    jdb.fan(uid, 525)
    films(fake_tmdb, 525, crew=((2401, "Director"),))
    release(fake_tmdb, 2401, kr(TODAY))
    fake_tmdb.route("/movie/2401", (503, {}))
    result = jdb.run()
    assert (result.status, result.stats["failed_snapshots"]) == ("incomplete", 1)
    assert jdb.reasons() == {} and jdb.state().last_success_date is None


def test_l13_db_failure_rolls_back_snapshot_and_notifications(jdb, fake_tmdb, monkeypatch):
    uid = jdb.user()
    jdb.fan(uid, 525)
    films(fake_tmdb, 525, crew=((2501, "Director"),))
    release(fake_tmdb, 2501, kr(TODAY))
    detail(fake_tmdb, 2501)
    real = job._upsert

    def broken(db, *args):
        real(db, *args)
        raise OperationalError("INSERT", {}, Exception("disk I/O error"))

    monkeypatch.setattr(job, "_upsert", broken)
    result = jdb.run()
    assert (result.status, result.stats["failed_writes"]) == ("incomplete", 1)
    with jdb.Session() as db:
        assert db.get(Movie, 2501) is None  # snapshot written in the same transaction: gone
    assert jdb.reasons() == {} and jdb.state().last_success_date is None

    monkeypatch.setattr(job, "_upsert", real)
    assert jdb.run().status == "done" and set(jdb.reasons()) == {(uid, 2501)}


def test_l14_restart_catches_up_missed_days(jdb, fake_tmdb):
    jdb.checkpoint("2026-12-07")
    uid = jdb.user()
    for mid, day in ((2601, "2026-12-06"), (2602, "2026-12-08"), (2603, "2026-12-09"),
                     (2604, TODAY), (2605, "2026-12-11")):  # fmt: skip
        jdb.bookmark(uid, mid, "2026-11-01T00:00")
        release(fake_tmdb, mid, kr(day))
    result = jdb.run()
    assert result.window == ("2026-12-07", TODAY)
    assert {m for _, m in jdb.reasons()} == {2602, 2603, 2604}
    assert jdb.state().last_success_date == TODAY


def test_l15_first_run_checks_only_today(jdb, fake_tmdb):
    uid = jdb.user()
    for i, day in enumerate(("2026-11-20", "2026-12-01", "2026-12-09", TODAY)):
        jdb.bookmark(uid, 2701 + i, "2026-01-01T00:00")
        release(fake_tmdb, 2701 + i, kr(day))
    result = jdb.run()
    assert result.window == (TODAY, TODAY)
    assert {m for _, m in jdb.reasons()} == {2704}


def test_l16_target_date_is_fixed_across_kst_midnight(jdb, fake_tmdb, clock):
    clock.t = clock.t.replace(hour=14, minute=59, second=50)  # 23:59:50 KST on 12-10
    uid = jdb.user()
    jdb.bookmark(uid, 2801)
    jdb.bookmark(uid, 2802)
    release(fake_tmdb, 2801, kr(TODAY))

    def after_midnight(_):
        clock.advance(seconds=20)  # 00:00:10 KST on 12-11 while the run is going
        return {"id": 2802, "results": [kr("2026-12-11")]}

    fake_tmdb.route("/movie/2802/release_dates", after_midnight)
    result = jdb.run()
    assert (result.status, result.target) == ("done", TODAY)
    assert {m for _, m in jdb.reasons()} == {2801}
    assert jdb.state().last_success_date == TODAY  # 12-11 is still to do


def test_l17_finished_day_is_skipped(jdb, fake_tmdb):
    jdb.checkpoint(TODAY)
    jdb.bookmark(jdb.user(), 2901)
    assert jdb.run().status == "already_done"
    assert fake_tmdb.calls == [] and jdb.state().lease_token is None


def test_l18_no_write_lock_is_held_during_tmdb_calls(jdb, fake_tmdb):
    uid = jdb.user()
    jdb.bookmark(uid, 3001)
    jdb.fan(uid, 525)
    path = jdb.engine.url.database
    probes = []

    def probe():
        conn = sqlite3.connect(path, timeout=0, isolation_level=None)
        try:
            conn.execute("BEGIN IMMEDIATE")  # fails at once if anyone holds the write lock
            conn.execute("ROLLBACK")
            probes.append(True)
        except sqlite3.OperationalError:
            probes.append(False)
        finally:
            conn.close()

    def credits_call(_):
        probe()
        return {"cast": [], "crew": []}

    def release_call(_):
        probe()
        return {"id": 3001, "results": [kr(TODAY)]}

    fake_tmdb.route("/person/525/movie_credits", credits_call)
    fake_tmdb.route("/movie/3001/release_dates", release_call)
    assert jdb.run().status == "done"
    assert probes == [True, True]


def test_l19_lookup_cap_never_counts_as_success(jdb, fake_tmdb, monkeypatch):
    monkeypatch.setattr(settings, "notification_max_lookups", 2)
    uid = jdb.user()
    for mid in (3101, 3102, 3103):
        jdb.bookmark(uid, mid)
        release(fake_tmdb, mid, kr(TODAY))
    result = jdb.run()
    assert (result.status, result.stats["movies_capped"]) == ("incomplete", 1)
    assert len(jdb.rows()) == 2 and jdb.state().last_success_date is None


def test_manual_cli_uses_the_same_rules(jdb, fake_tmdb, capsys):
    jdb.bookmark(jdb.user(), 3201)
    release(fake_tmdb, 3201, kr(TODAY))
    assert job.main([]) == 0
    assert '"status": "done"' in capsys.readouterr().out
    assert job.main([TODAY]) == 0  # already done: same checkpoint
    assert len(jdb.rows()) == 1


# --- scheduler (L-20) -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kst", "last", "expected"),
    [
        ("08:59", None, None),  # first run waits for the run hour
        ("09:00", None, TODAY),
        ("08:00", "2026-12-08", "2026-12-09"),  # yesterday was missed: catch up now
        ("08:00", "2026-12-09", None),
        ("12:00", "2026-12-09", TODAY),
        ("12:00", TODAY, None),
    ],
)
def test_due_target(clock, kst, last, expected):
    hour, minute = map(int, kst.split(":"))
    clock.t = datetime(2026, 12, 10, hour, minute, tzinfo=clock_module.KST).astimezone(UTC)
    assert job.due_target(last) == expected


def test_l20_scheduler_disabled_does_not_start(monkeypatch):
    monkeypatch.setattr(settings, "notification_scheduler_enabled", False)
    sched = job.Scheduler()
    sched.start()
    assert not sched.running
    sched.stop()


def test_l20_scheduler_runs_survives_errors_and_stops(monkeypatch):
    monkeypatch.setattr(settings, "notification_scheduler_enabled", True)
    monkeypatch.setattr(settings, "notification_check_seconds", 0.01)
    monkeypatch.setattr(settings, "notification_retry_seconds", 0)
    calls = []

    def fake_run(stop):
        calls.append(stop())
        if len(calls) == 1:
            raise RuntimeError("TMDB exploded")  # must not kill the loop
        return None

    monkeypatch.setattr(job, "run_if_due", fake_run)
    sched = job.Scheduler()
    sched.start()
    deadline = time.monotonic() + 5
    while len(calls) < 3 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert sched.running and len(calls) >= 3 and not any(calls)
    sched.stop()
    assert not sched.running


def test_l20_failed_run_waits_for_the_retry_interval(monkeypatch):
    monkeypatch.setattr(settings, "notification_scheduler_enabled", True)
    monkeypatch.setattr(settings, "notification_check_seconds", 0.01)
    monkeypatch.setattr(settings, "notification_retry_seconds", 3600)
    calls = []
    monkeypatch.setattr(
        job, "run_if_due", lambda stop: calls.append(1) or job.Result("incomplete", TODAY)
    )
    sched = job.Scheduler()
    sched.start()
    time.sleep(0.2)
    sched.stop()
    assert calls == [1]


def test_l20_lifespan_starts_and_stops_the_scheduler(monkeypatch):
    monkeypatch.setattr(settings, "notification_scheduler_enabled", True)
    monkeypatch.setattr(job, "run_if_due", lambda stop: None)
    with TestClient(app) as c:
        assert job.scheduler.running
        assert c.get("/api/health/live").status_code == 200
    assert not job.scheduler.running
    monkeypatch.setattr(settings, "notification_scheduler_enabled", False)
    with TestClient(app):
        assert not job.scheduler.running
