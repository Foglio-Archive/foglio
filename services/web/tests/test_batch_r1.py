"""FGL-11-B-R1: bounded batch progress (CAP-01..14), safe shutdown (STOP-01..11), fresh
release data for the batch (R1-05) and scheduler settings (R1-03).

Lookup caps are lowered to 2-3 so every case is small and deterministic; thread ordering
uses Events, never sleeps that guess timings."""
# ruff: noqa: F811 - the jdb fixture is imported from test_notification_batch

import threading
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select

from app.clients.tmdb import tmdb
from app.core.cache import cache
from app.core.config import Settings, settings
from app.jobs import release_notifications as job
from app.main import app
from app.models import BatchState
from app.services.movies import kr_release
from app.services.people import filmography
from tests.test_movies import movie_detail
from tests.test_notification_batch import (
    TODAY,
    detail,
    films,
    jdb,  # noqa: F401 - fixture
    kr,
    release,
)

COMPOSE = Path(__file__).resolve().parents[3] / "compose.yaml"


@pytest.fixture
def cap(monkeypatch):
    def set_cap(n: int) -> None:
        monkeypatch.setattr(settings, "notification_max_lookups", n)

    return set_cap


def progress_rows(jdb) -> list[str]:
    """Person / movie progress rows (R2: the pending_start window row is not progress)."""
    with jdb.Session() as db:
        names = db.scalars(select(BatchState.job_name).where(BatchState.job_name != job.JOB))
        return sorted(n for n in names if n != job.PENDING_START)


def run_until_done(jdb, limit: int = 10, target=None) -> list:
    state = jdb.state()
    before = state.last_success_date if state else None
    results = []
    for _ in range(limit):
        results.append(jdb.run(target))
        if results[-1].status == "done":
            return results
        assert jdb.state().last_success_date == before  # CAP-08: no checkpoint before the end
    raise AssertionError(f"not done after {limit} runs: {[r.status for r in results]}")


# --- CAP: bounded progress ------------------------------------------------------------------


def directors(jdb, fake, uid, pids, released=True):
    """Each person directed one movie (pid * 10) released today (or never in KR)."""
    for pid in pids:
        jdb.fan(uid, pid)
        films(fake, pid, crew=((pid * 10, "Director"),))
        detail(fake, pid * 10)
        release(fake, pid * 10, *([kr(TODAY)] if released else []))


def test_cap01_persons_below_cap(jdb, fake_tmdb, cap):
    cap(3)
    uid = jdb.user()
    directors(jdb, fake_tmdb, uid, (601, 602))
    assert jdb.run().status == "done"
    assert set(jdb.reasons()) == {(uid, 6010), (uid, 6020)}


def test_cap02_persons_exactly_at_cap(jdb, fake_tmdb, cap):
    cap(3)
    uid = jdb.user()
    directors(jdb, fake_tmdb, uid, (611, 612, 613))
    result = jdb.run()
    assert result.status == "done" and "persons_capped" not in result.stats
    assert len(jdb.reasons()) == 3 and progress_rows(jdb) == []


def test_cap03_persons_over_cap_reach_the_back_persons(jdb, fake_tmdb, cap):
    cap(2)
    uid = jdb.user()
    pids = (621, 622, 623, 624, 625)
    directors(jdb, fake_tmdb, uid, pids)
    results = run_until_done(jdb)
    assert [r.status for r in results] == ["incomplete", "incomplete", "done"]
    assert results[0].stats["persons_capped"] == 3
    assert set(jdb.reasons()) == {(uid, pid * 10) for pid in pids}
    for pid in pids:  # every filmography fetched once: finished persons are not repeated
        assert fake_tmdb.count(f"/person/{pid}/movie_credits") == 1
    assert progress_rows(jdb) == [] and jdb.state().last_success_date == TODAY


def test_cap04_movies_below_cap(jdb, fake_tmdb, cap):
    cap(3)
    uid = jdb.user()
    for mid in (6301, 6302):
        jdb.bookmark(uid, mid)
        release(fake_tmdb, mid, kr(TODAY))
    assert jdb.run().status == "done" and len(jdb.reasons()) == 2


def test_cap05_movies_over_cap_reach_the_back_movies(jdb, fake_tmdb, cap):
    cap(2)
    uid = jdb.user()
    mids = (6401, 6402, 6403, 6404, 6405)
    for mid in mids:
        jdb.bookmark(uid, mid)
        release(fake_tmdb, mid, kr(TODAY))
    results = run_until_done(jdb)
    assert results[0].stats["movies_capped"] == 3 and len(results) == 3
    assert set(jdb.reasons()) == {(uid, mid) for mid in mids}


def test_cap06_unreleased_front_movies_do_not_block_the_back(jdb, fake_tmdb, cap):
    cap(2)
    uid = jdb.user()
    for mid in (6501, 6502, 6503, 6504):  # sorted first, never released in KR
        jdb.bookmark(uid, mid)
        release(fake_tmdb, mid, kr("2027-03-01"))
    for mid in (6505, 6506):
        jdb.bookmark(uid, mid)
        release(fake_tmdb, mid, kr(TODAY))
    run_until_done(jdb)
    assert set(jdb.reasons()) == {(uid, 6505), (uid, 6506)}
    for mid in range(6501, 6507):  # each unreleased movie was looked up once, not every run
        assert fake_tmdb.count(f"/movie/{mid}/release_dates") == 1


def test_cap07_failed_lookups_are_retried_and_only_they(jdb, fake_tmdb, cap):
    cap(3)
    uid = jdb.user()
    for mid in (6601, 6602):
        jdb.bookmark(uid, mid)
        release(fake_tmdb, mid, kr("2027-01-01"))
    jdb.bookmark(uid, 6603)
    outage = [(500, {})] * 3  # every client attempt of the first run fails
    fake_tmdb.route("/movie/6603/release_dates", *outage, {"id": 6603, "results": [kr(TODAY)]})
    first = jdb.run()
    assert (first.status, first.stats["failed_releases"]) == ("incomplete", 1)
    assert jdb.reasons() == {}  # a failure is never read as "no KR release"
    second = jdb.run()
    assert second.status == "done" and second.stats["release_lookups"] == 1
    assert set(jdb.reasons()) == {(uid, 6603)}
    assert fake_tmdb.count("/movie/6601/release_dates") == 1


def test_cap08_checkpoint_waits_for_every_target(jdb, fake_tmdb, cap):
    cap(2)
    jdb.checkpoint("2026-12-09")
    uid = jdb.user()
    for mid in (6701, 6702, 6703):
        jdb.bookmark(uid, mid)
        release(fake_tmdb, mid, kr("2027-01-01"))
    assert jdb.run().status == "incomplete"
    assert jdb.state().last_success_date == "2026-12-09"
    assert progress_rows(jdb)  # progress is kept separately from the checkpoint
    assert jdb.run().status == "done"
    assert jdb.state().last_success_date == TODAY and progress_rows(jdb) == []


def test_cap09_resumed_runs_create_no_duplicates(jdb, fake_tmdb, cap, clock):
    cap(2)
    a, b = jdb.user(), jdb.user()
    jdb.fan(a, 681)
    jdb.fan(b, 681)
    films(fake_tmdb, 681, cast=(6801, 6802, 6803))
    for mid in (6801, 6802, 6803):
        jdb.bookmark(a, mid)
        detail(fake_tmdb, mid)
        release(fake_tmdb, mid, kr(TODAY))
    first = jdb.run()
    created = {k: r.created_at for k, r in jdb.rows().items()}
    clock.advance(minutes=30)
    run_until_done(jdb)
    rows = jdb.rows()
    assert len(rows) == 6 and all(rows[k].created_at == v for k, v in created.items())
    assert {k: v for k, v in jdb.reasons().items() if k[0] == a} == {
        (a, m): (1, 1) for m in (6801, 6802, 6803)
    }
    assert first.status == "incomplete" and jdb.run().status == "already_done"


def test_cap10_restart_resumes_from_stored_progress(jdb, fake_tmdb, cap, clock):
    cap(2)
    uid = jdb.user()
    for mid in (6901, 6902, 6903, 6904):
        jdb.bookmark(uid, mid)
        release(fake_tmdb, mid, kr("2027-01-01"))
    jdb.bookmark(uid, 6905)
    release(fake_tmdb, 6905, kr(TODAY))
    assert jdb.run().status == "incomplete"
    # Crash: a runner took the lease and died; memory (TMDB cache, sessions) is gone.
    with jdb.Session() as db:
        assert job.acquire_lease(db) is not None
    cache.clear()
    jdb.engine.dispose()
    assert jdb.run().status == "locked"
    clock.advance(seconds=settings.notification_lease_seconds + 1)
    run_until_done(jdb)
    assert set(jdb.reasons()) == {(uid, 6905)}
    assert fake_tmdb.count("/movie/6901/release_dates") == 1  # done before the crash


def test_cap11_relations_added_between_runs_are_picked_up(jdb, fake_tmdb, cap):
    cap(2)
    uid = jdb.user()
    for mid in (7001, 7002, 7003):
        jdb.bookmark(uid, mid)
        release(fake_tmdb, mid, kr("2027-01-01"))
    assert jdb.run().status == "incomplete"
    newcomer = jdb.user()
    jdb.bookmark(newcomer, 7004)
    release(fake_tmdb, 7004, kr(TODAY))
    directors(jdb, fake_tmdb, newcomer, (701,))
    run_until_done(jdb)
    assert set(jdb.reasons()) == {(newcomer, 7004), (newcomer, 7010)}


def test_cap12_relations_removed_between_runs_get_nothing(jdb, fake_tmdb, cap):
    cap(2)
    uid = jdb.user()
    for mid in (7101, 7102):
        jdb.bookmark(uid, mid)
        release(fake_tmdb, mid, kr("2027-01-01"))
    jdb.bookmark(uid, 7103)
    release(fake_tmdb, 7103, kr(TODAY))
    assert jdb.run().status == "incomplete"
    with jdb.Session() as db:  # unbookmarked before its turn came
        db.execute(
            job.UserMovieRecord.__table__.delete().where(
                job.UserMovieRecord.movie_id == 7103, job.UserMovieRecord.user_id == uid
            )
        )
        db.commit()
    run_until_done(jdb)
    assert jdb.reasons() == {}


def test_cap13_several_missed_days_are_recovered_under_the_cap(jdb, fake_tmdb, cap):
    cap(2)
    jdb.checkpoint("2026-12-06")
    uid = jdb.user()
    days = {7201: "2026-12-06", 7202: "2026-12-08", 7203: "2026-12-09", 7204: TODAY}
    for mid, day in days.items():
        jdb.bookmark(uid, mid)
        release(fake_tmdb, mid, kr(day))
    for mid in (7205, 7206):
        jdb.bookmark(uid, mid)
        release(fake_tmdb, mid, kr("2026-12-05"))  # before the window
    results = run_until_done(jdb)
    assert results[0].window == ("2026-12-06", TODAY)
    assert set(jdb.reasons()) == {(uid, mid) for mid in days}


def test_cap14_a_runner_that_lost_the_lease_cannot_store_progress(jdb, clock):
    stale, _ = job.acquire_lease(jdb.Session())
    clock.advance(seconds=settings.notification_lease_seconds + 1)
    fresh, _ = job.acquire_lease(jdb.Session())
    with jdb.Session() as db, pytest.raises(job.LeaseLost):
        job.mark_progress(db, stale, "movie", [7301], TODAY)
    assert progress_rows(jdb) == []
    with jdb.Session() as db:
        job.mark_progress(db, fresh, "movie", [7301], TODAY)
    assert progress_rows(jdb) == [f"{job.JOB}:movie:7301"]


def test_cap14_lease_lost_mid_lookup_writes_no_progress(jdb, fake_tmdb, clock):
    uid = jdb.user()
    jdb.bookmark(uid, 7401)

    def lose_the_lease(_):
        clock.advance(seconds=settings.notification_lease_seconds + 1)
        assert job.acquire_lease(jdb.Session()) is not None
        return {"id": 7401, "results": [kr("2027-01-01")]}

    fake_tmdb.route("/movie/7401/release_dates", lose_the_lease)
    assert jdb.run().status == "lease_lost"
    assert progress_rows(jdb) == [] and jdb.state().last_success_date is None


# --- STOP: safe shutdown --------------------------------------------------------------------


class Stopper:
    """stop() callable for job.run; trip() is called from inside a fake TMDB response."""

    def __init__(self) -> None:
        self.flag = threading.Event()

    def __call__(self) -> bool:
        return self.flag.is_set()

    def trip(self, response):
        def respond(_):
            self.flag.set()
            return response

        return respond


def assert_interrupted(jdb, result) -> None:
    """STOP-07: an interrupted run frees its lease and never moves the checkpoint."""
    assert result.status == "incomplete"
    state = jdb.state()
    assert (state.last_success_date, state.lease_token) == (None, None)


def test_stop02_stop05_during_release_lookups_no_new_tmdb_call(jdb, fake_tmdb, monkeypatch):
    monkeypatch.setattr(settings, "notification_workers", 1)
    stop = Stopper()
    uid = jdb.user()
    for mid in (7501, 7502, 7503):
        jdb.bookmark(uid, mid)
        release(fake_tmdb, mid, kr(TODAY))
    fake_tmdb.route("/movie/7501/release_dates", stop.trip({"id": 7501, "results": [kr(TODAY)]}))
    assert_interrupted(jdb, job.run(stop=stop))
    assert fake_tmdb.count("/movie/7502/release_dates") == 0
    assert fake_tmdb.count("/movie/7503/release_dates") == 0
    assert jdb.reasons() == {} and progress_rows(jdb) == []  # STOP-06


def test_stop03_during_filmography_lookups(jdb, fake_tmdb, monkeypatch):
    monkeypatch.setattr(settings, "notification_workers", 1)
    stop = Stopper()
    uid = jdb.user()
    directors(jdb, fake_tmdb, uid, (751, 752))
    fake_tmdb.route("/person/751/movie_credits", stop.trip({"cast": [], "crew": []}))
    assert_interrupted(jdb, job.run(stop=stop))
    assert fake_tmdb.count("/person/752/movie_credits") == 0
    assert fake_tmdb.count("/movie/7520/release_dates") == 0


def test_stop04_stop06_during_snapshot_fetch_nothing_is_stored(jdb, fake_tmdb):
    stop = Stopper()
    uid = jdb.user()
    jdb.fan(uid, 761)
    films(fake_tmdb, 761, crew=((7610, "Director"),))
    release(fake_tmdb, 7610, kr(TODAY))
    fake_tmdb.route("/movie/7610", stop.trip(movie_detail(7610)))
    assert_interrupted(jdb, job.run(stop=stop))
    assert jdb.reasons() == {} and progress_rows(jdb) == []
    with jdb.Session() as db:
        assert db.get(job.Movie, 7610) is None


def test_stop10_restart_after_an_interrupted_run_recovers(jdb, fake_tmdb, monkeypatch):
    monkeypatch.setattr(settings, "notification_workers", 1)
    stop = Stopper()
    uid = jdb.user()
    for mid in (7701, 7702):
        jdb.bookmark(uid, mid)
        release(fake_tmdb, mid, kr(TODAY))
    fake_tmdb.route("/movie/7701/release_dates", stop.trip({"id": 7701, "results": [kr(TODAY)]}))
    assert_interrupted(jdb, job.run(stop=stop))
    release(fake_tmdb, 7701, kr(TODAY))
    assert jdb.run().status == "done"
    assert set(jdb.reasons()) == {(uid, 7701), (uid, 7702)}


def test_stop11_lease_lost_runner_writes_nothing(jdb, fake_tmdb, clock):
    uid = jdb.user()
    jdb.fan(uid, 781)
    films(fake_tmdb, 781, crew=((7810, "Director"),))
    release(fake_tmdb, 7810, kr(TODAY))

    def stall(_):  # snapshot fetch outlives the lease; another runner takes it
        clock.advance(seconds=settings.notification_lease_seconds + 1)
        assert job.acquire_lease(jdb.Session()) is not None
        return movie_detail(7810)

    fake_tmdb.route("/movie/7810", stall)
    assert jdb.run().status == "lease_lost"
    assert jdb.reasons() == {} and progress_rows(jdb) == []


@pytest.fixture
def blocking_run(monkeypatch):
    """run_if_due that blocks until released, like a run stuck in a TMDB call."""
    monkeypatch.setattr(settings, "notification_scheduler_enabled", True)
    monkeypatch.setattr(settings, "notification_check_seconds", 0.01)
    entered, release_run = threading.Event(), threading.Event()

    def fake_run(stop):
        entered.set()
        release_run.wait(10)
        return None

    monkeypatch.setattr(job, "run_if_due", fake_run)
    yield entered, release_run
    release_run.set()


def test_stop01_idle_scheduler_stops(monkeypatch):
    monkeypatch.setattr(settings, "notification_scheduler_enabled", True)
    monkeypatch.setattr(settings, "notification_check_seconds", 3600)
    monkeypatch.setattr(job, "run_if_due", lambda stop: None)
    sched = job.Scheduler()
    sched.start()
    assert sched.running
    assert sched.stop(timeout=5) is True and not sched.running


def test_stop08_stop09_busy_thread_is_kept_and_not_started_twice(blocking_run):
    entered, release_run = blocking_run
    sched = job.Scheduler()
    sched.start()
    assert entered.wait(5)
    first = sched._thread
    assert sched.stop(timeout=0.05) is False  # still in its run: reference kept
    assert sched.running and sched._thread is first
    sched.start()  # STOP-09: the old thread is alive, no second one
    assert sched._thread is first
    release_run.set()
    assert sched.stop(timeout=5) is True and not sched.running


def test_stop08_lifespan_keeps_tmdb_open_while_the_run_is_alive(blocking_run, monkeypatch):
    entered, release_run = blocking_run
    closed = []
    monkeypatch.setattr(tmdb, "close", lambda: closed.append(True))
    monkeypatch.setattr(job, "SHUTDOWN_WAIT", 0.05)
    with TestClient(app):
        assert entered.wait(5)
    assert closed == [] and job.scheduler.running  # the run still holds the client
    release_run.set()
    assert job.scheduler.stop(timeout=5) is True
    with TestClient(app):  # normal case: thread ends first, then the client closes
        pass
    assert closed == [True]


def test_stop08_lifespan_closes_tmdb_after_the_thread(monkeypatch):
    monkeypatch.setattr(settings, "notification_scheduler_enabled", True)
    order = []
    monkeypatch.setattr(job, "run_if_due", lambda stop: None)
    real_stop = job.scheduler.stop

    def stop(timeout=None):
        done = real_stop(timeout)
        order.append(("stopped", done))
        return done

    monkeypatch.setattr(job.scheduler, "stop", stop)
    monkeypatch.setattr(tmdb, "close", lambda: order.append("close"))
    with TestClient(app):
        pass
    assert order == [("stopped", True), "close"]


# --- R1-05: fresh filmography and release dates ---------------------------------------------


def test_new_film_missing_from_the_cached_filmography_is_found(jdb, fake_tmdb):
    uid = jdb.user()
    jdb.fan(uid, 801)
    fake_tmdb.route(
        "/person/801/movie_credits",
        {"cast": [], "crew": []},  # what the people page cached earlier
        {"cast": [], "crew": [movie_detail(8010) | {"job": "Director"}]},
    )
    assert filmography(801) == []  # cached by the normal (TTL) path
    detail(fake_tmdb, 8010)
    release(fake_tmdb, 8010, kr(TODAY))
    assert jdb.run().status == "done"
    assert set(jdb.reasons()) == {(uid, 8010)}
    assert filmography(801) == []  # the batch did not touch the shared cache entry


def test_changed_kr_date_is_read_fresh(jdb, fake_tmdb):
    uid = jdb.user()
    jdb.bookmark(uid, 8101)
    fake_tmdb.route(
        "/movie/8101/release_dates",
        {"id": 8101, "results": [kr("2027-02-01")]},
        {"id": 8101, "results": [kr(TODAY)]},  # moved up after the detail page cached it
    )
    assert kr_release(8101)[0] == "2027-02-01"
    assert jdb.run().status == "done" and set(jdb.reasons()) == {(uid, 8101)}


def test_filmography_failure_keeps_the_checkpoint(jdb, fake_tmdb):
    jdb.fan(jdb.user(), 821)
    fake_tmdb.route("/person/821/movie_credits", (502, {}))
    result = jdb.run()
    assert (result.status, result.stats["failed_persons"]) == ("incomplete", 1)
    assert jdb.state().last_success_date is None and progress_rows(jdb) == []


def test_bad_filmography_body_is_a_failure_and_never_cached(jdb, fake_tmdb):
    jdb.fan(jdb.user(), 831)
    fake_tmdb.route(
        "/person/831/movie_credits", {"cast": "oops", "crew": []}, {"cast": [], "crew": []}
    )
    assert jdb.run().stats["failed_persons"] == 1
    assert filmography(831) == []  # the bad body was not stored: a fresh load
    assert fake_tmdb.count("/person/831/movie_credits") == 2


def test_normal_filmography_cache_is_unchanged(fake_tmdb):
    films(fake_tmdb, 841, cast=(8410,))
    filmography(841)
    filmography(841)
    assert fake_tmdb.count("/person/841/movie_credits") == 1


def test_low_quality_film_by_a_favorite_actor_still_notifies(jdb, fake_tmdb):
    uid = jdb.user()
    jdb.fan(uid, 851)
    films(fake_tmdb, 851, cast=(8510,), crew=((8511, "Producer"),))
    detail(fake_tmdb, 8510, vote_count=0, vote_average=0, overview="", poster_path=None)
    release(fake_tmdb, 8510, kr(TODAY))
    release(fake_tmdb, 8511, kr(TODAY))
    assert jdb.run().status == "done"
    assert jdb.reasons() == {(uid, 8510): (1, 0)}  # producer credit (8511) does not count


# --- R1-03: settings ------------------------------------------------------------------------

NOTIFICATION_VARS = {
    "NOTIFICATION_SCHEDULER_ENABLED": "true",
    "NOTIFICATION_RUN_HOUR_KST": "9",
    "NOTIFICATION_CHECK_SECONDS": "300",
    "NOTIFICATION_RETRY_SECONDS": "1800",
    "NOTIFICATION_LEASE_SECONDS": "600",
    "NOTIFICATION_MAX_LOOKUPS": "3000",
    "NOTIFICATION_WORKERS": "4",
}


def test_compose_passes_notification_settings_to_web_only():
    services = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]
    web = services["web"]["environment"]
    for name, default in NOTIFICATION_VARS.items():
        assert web.get(name) == f"${{{name}:-{default}}}", name
    for other in ("frontend", "ai", "game"):
        assert not any(
            k.startswith("NOTIFICATION_") for k in services[other].get("environment", {})
        )


def test_compose_defaults_equal_the_settings_defaults():
    for name, default in NOTIFICATION_VARS.items():  # conftest overrides the env, not these
        assert str(Settings.model_fields[name.lower()].default).lower() == default, name


def test_env_values_reach_settings(monkeypatch):
    for name, value in {
        "NOTIFICATION_SCHEDULER_ENABLED": "false",
        "NOTIFICATION_RUN_HOUR_KST": "7",
        "NOTIFICATION_MAX_LOOKUPS": "50",
        "NOTIFICATION_WORKERS": "2",
    }.items():
        monkeypatch.setenv(name, value)
    s = Settings(_env_file=None)
    assert (s.notification_scheduler_enabled, s.notification_run_hour_kst) == (False, 7)
    assert (s.notification_max_lookups, s.notification_workers) == (50, 2)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("NOTIFICATION_SCHEDULER_ENABLED", "maybe"),
        ("NOTIFICATION_SCHEDULER_ENABLED", ""),
        ("NOTIFICATION_RUN_HOUR_KST", "24"),
        ("NOTIFICATION_RUN_HOUR_KST", "-1"),
        ("NOTIFICATION_CHECK_SECONDS", "0"),
        ("NOTIFICATION_RETRY_SECONDS", "0"),
        ("NOTIFICATION_LEASE_SECONDS", "10"),
        ("NOTIFICATION_MAX_LOOKUPS", "0"),
        ("NOTIFICATION_WORKERS", "0"),
        ("NOTIFICATION_WORKERS", "9"),  # above TMDB_MAX_CONCURRENCY (8)
        ("NOTIFICATION_WORKERS", "four"),
    ],
)
def test_invalid_settings_fail_at_startup(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError, match=name.lower()):
        Settings(_env_file=None)


def test_settings_errors_never_echo_other_secrets(monkeypatch):
    monkeypatch.setenv("TMDB_API_TOKEN", "tmdb-secret-value-for-test")
    monkeypatch.setenv("NOTIFICATION_WORKERS", "99")
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None)
    assert "notification_workers" in str(exc.value)
    assert "tmdb-secret-value-for-test" not in str(exc.value)
