"""Daily KR release notifications (03 §10, 04 §4.5 / §7) and the in-process scheduler.

One run, for a target KST date fixed at its start:
  lease (BEGIN IMMEDIATE) -> current watchlist / favorite artists (read) -> filmographies and
  KR theatrical dates from TMDB (no DB transaction open, bounded pool, lease renewed per chunk)
  -> per released movie one short write: lease check, snapshot if missing, relations re-read,
  upsert (reasons OR-merged, created_at / read_at kept) -> checkpoint only if nothing failed.

Window: [last success date, target] (the last success day is re-checked so a same-day
registration made after that run still counts; UNIQUE(user_id, movie_id) makes it idempotent).
Before any run has finished, the window starts at the first target ever tried, kept in the
"<JOB>:pending_start" row, so a later day or a restart still covers the unfinished days (no
backfill of releases before that first day).

Lookups per phase are capped (NOTIFICATION_MAX_LOOKUPS). A run past the cap is partial, and
what it resolved is kept as progress rows in batch_state ("<JOB>:person:<id>" = filmography
fully handled for its current favorites, "<JOB>:movie:<id>" = no KR release in the window;
last_success_date = target), so the next run starts on the rest, also after a restart. A
person row carries a fingerprint of who favorites the person since when: a new, removed or
re-registered favorite no longer matches it, and the person is looked up again. The
checkpoint moves only when a run finishes everything left, and the same transaction deletes
those rows and pending_start.

Stop requests are checked right before every write transaction starts (pending_start,
progress, a movie's notifications, the checkpoint): after a request none starts, and a
transaction that already began commits or rolls back as one unit.

Run by hand (same lease / checkpoint rules): python -m app.jobs.release_notifications [DATE]
"""

import hashlib
import json
import logging
import sys
import threading
import time
import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.clients.tmdb import TmdbError, TmdbNotFound
from app.core import clock
from app.core.config import settings
from app.core.db import SessionLocal, begin_immediate
from app.models import BatchState, FavoriteArtist, Movie, Notification, UserMovieRecord
from app.services.movies import kr_release
from app.services.people import filmography
from app.services.snapshots import fetch_movie_snapshot, write_movie_snapshot

log = logging.getLogger("app.jobs.release_notifications")

JOB = "release_notifications"
CHUNK = 20  # lookups between lease renewals / stop checks
CREDITED = {"actor", "director"}  # other crew roles do not trigger artist notifications
PROGRESS = f"{JOB}:"  # prefix of the per-target progress rows (see module docstring)
PENDING_START = f"{PROGRESS}pending_start"  # window start until the first run finishes
# Lifespan waits this long for a run to stop before giving up on closing the TMDB client.
# The run checks the stop flag before every lookup, so it ends after the calls in flight
# (one attempt <= tmdb_timeout_seconds, 5 s). Docker's default stop grace is 10 s.
SHUTDOWN_WAIT = 8.0
STOPPED = object()  # a lookup skipped because shutdown was requested


class LeaseLost(Exception):
    """Our lease expired or another runner owns it: stop without writing anything more."""


# --- lease (batch_state row) ----------------------------------------------------------------


def _live(token: str) -> tuple:
    return (
        BatchState.job_name == JOB,
        BatchState.lease_token == token,
        BatchState.lease_until > clock.to_db(clock.now()),
    )


def _lease_until() -> str:
    return clock.to_db(clock.now() + timedelta(seconds=settings.notification_lease_seconds))


def acquire_lease(db: Session) -> tuple[str, str | None] | None:
    """A fresh token unless a live lease exists. Returns (token, last_success_date) or None."""
    begin_immediate(db)
    now = clock.to_db(clock.now())
    state = db.get(BatchState, JOB, populate_existing=True)
    if state is None:
        state = BatchState(job_name=JOB, updated_at=now)
        db.add(state)
    elif state.lease_token and state.lease_until and state.lease_until > now:
        db.rollback()
        return None
    token = str(uuid.uuid4())
    state.lease_token, state.lease_until, state.updated_at = token, _lease_until(), now
    last = state.last_success_date  # read before commit expires the object
    db.commit()
    return token, last


def renew_lease(db: Session, token: str) -> None:
    """Extend our own live lease; an expired or taken one is never revived."""
    begin_immediate(db)
    renewed = db.execute(
        update(BatchState)
        .where(*_live(token))
        .values(lease_until=_lease_until(), updated_at=clock.to_db(clock.now()))
        .execution_options(synchronize_session=False)
    ).rowcount
    db.commit()
    if renewed != 1:
        raise LeaseLost()


def release_lease(db: Session, token: str, success_date: str | None = None) -> bool:
    """Clear our lease. With success_date the checkpoint also moves (never backwards), and
    only while the lease is still live: a stale runner cannot complete a day."""
    if db.in_transaction():
        db.rollback()
    begin_immediate(db)
    values: dict[str, Any] = {
        "lease_token": None,
        "lease_until": None,
        "updated_at": clock.to_db(clock.now()),
    }
    if success_date is None:
        where = (BatchState.job_name == JOB, BatchState.lease_token == token)
    else:
        where = _live(token)
        values["last_success_date"] = func.max(
            func.coalesce(BatchState.last_success_date, ""), success_date
        )
    done = db.execute(
        update(BatchState).where(*where).values(values).execution_options(synchronize_session=False)
    ).rowcount
    if done == 1 and success_date is not None:  # the day is finished: its progress is moot
        db.execute(
            delete(BatchState).where(
                BatchState.job_name.startswith(PROGRESS, autoescape=True),
                BatchState.last_success_date <= success_date,
            )
        )
    db.commit()
    return done == 1


def check_lease(db: Session, token: str) -> None:
    """Inside the caller's write transaction: raise LeaseLost unless we still hold the lease."""
    if db.scalar(select(BatchState.job_name).where(*_live(token))) is None:
        raise LeaseLost()


def _progress(db: Session, kind: str, target: str) -> set[str]:
    """Keys ("<id>" or "<id>:<fingerprint>") resolved for this target by earlier runs."""
    prefix = f"{PROGRESS}{kind}:"
    rows = db.scalars(
        select(BatchState.job_name).where(
            BatchState.job_name.startswith(prefix, autoescape=True),
            BatchState.last_success_date >= target,
        )
    )
    return {name.removeprefix(prefix) for name in rows}


def mark_progress(
    db: Session,
    token: str,
    kind: str,
    keys: Iterable,
    target: str,
    stop: Callable[[], bool] = lambda: False,
) -> None:
    """Record keys as resolved for target, only while we hold the lease (one transaction)
    and no stop was requested before it starts."""
    names = [f"{PROGRESS}{kind}:{k}" for k in sorted(keys)]
    if not names or stop():
        return
    begin_immediate(db)
    try:
        check_lease(db, token)
        now = clock.to_db(clock.now())
        for i in range(0, len(names), 300):
            stmt = insert(BatchState).values(
                [
                    {"job_name": n, "last_success_date": target, "updated_at": now}
                    for n in names[i : i + 300]
                ]  # fmt: skip
            )
            db.execute(
                stmt.on_conflict_do_update(
                    index_elements=["job_name"],
                    set_={
                        "last_success_date": func.max(
                            func.coalesce(BatchState.last_success_date, ""),
                            stmt.excluded.last_success_date,
                        ),
                        "updated_at": stmt.excluded.updated_at,
                    },
                )
            )
        db.commit()
    except BaseException:
        db.rollback()
        raise


def _first_start(db: Session, token: str, target: str) -> str:
    """Window start while no run has finished: the earliest target tried so far, stored so
    it survives other days and restarts. Moving it earlier (an older target given by hand)
    drops the progress made for the later start, which no longer covers the window."""
    begin_immediate(db)
    try:
        check_lease(db, token)
        now = clock.to_db(clock.now())
        row = db.get(BatchState, PENDING_START, populate_existing=True)
        if row is None:
            start = target
            db.add(BatchState(job_name=PENDING_START, last_success_date=start, updated_at=now))
        elif target < (start := row.last_success_date):
            start = target
            db.execute(
                delete(BatchState).where(
                    BatchState.job_name.startswith(PROGRESS, autoescape=True),
                    BatchState.job_name != PENDING_START,
                )
            )
            row.last_success_date, row.updated_at = start, now
        db.commit()
    except BaseException:
        db.rollback()
        raise
    return start


# --- one run --------------------------------------------------------------------------------


@dataclass
class Result:
    status: str  # done | already_done | locked | incomplete | lease_lost
    target: str
    window: tuple[str, str] | None = None
    stats: dict[str, int] = field(default_factory=lambda: defaultdict(int))


def _kst_day(db_time: str) -> str:
    return clock.kst_date(clock.from_db(db_time))


def _relations(
    db: Session,
) -> tuple[dict[int, set[str]], dict[int, set[str]], dict[int, str]]:
    """Current watchlist users per movie, favorite users per person and a fingerprint of
    each person's favorites (user ids with their added_at), from one read."""
    watch: dict[int, set[str]] = defaultdict(set)
    fans: dict[int, set[str]] = defaultdict(set)
    marks: dict[int, list[str]] = defaultdict(list)
    for uid, mid in db.execute(
        select(UserMovieRecord.user_id, UserMovieRecord.movie_id).where(
            UserMovieRecord.status == "bookmarked"
        )
    ):
        watch[mid].add(uid)
    for uid, pid, at in db.execute(
        select(FavoriteArtist.user_id, FavoriteArtist.person_id, FavoriteArtist.added_at)
    ):
        fans[pid].add(uid)
        marks[pid].append(f"{uid}|{at}")
    db.rollback()  # no read transaction stays open during TMDB calls
    prints = {
        pid: hashlib.sha256("\n".join(sorted(m)).encode()).hexdigest()[:16]
        for pid, m in marks.items()
    }
    return watch, fans, prints


def _credited_movies(person_id: int) -> set[int]:
    """Movies the person directed or acted in, fresh from TMDB (the people page's cached copy
    could miss a newly added film); adult titles excluded."""
    try:
        films = filmography(person_id, ttl=0)
    except TmdbNotFound:
        return set()  # person gone from TMDB: nothing to look up (not a failure)
    return {f["movie"]["id"] for f in films if CREDITED & set(f["roles"])}


def _kr_date(movie_id: int) -> str | None:
    """KR theatrical (type 3) date, fresh from TMDB (cache bypassed). None = confirmed none."""
    try:
        return kr_release(movie_id, ttl=0)[0]
    except TmdbNotFound:
        return None


def _lookup(
    db: Session,
    token: str,
    keys: list,
    fn: Callable,
    stop: Callable[[], bool],
    on_chunk: Callable[[dict], None] | None = None,
) -> dict | None:
    """fn(key) for every key on a bounded pool; a failure is kept as its TmdbError.
    The lease is renewed before each chunk and on_chunk(results) saves progress after it.
    None when asked to stop: no call starts after the request, only those in flight finish."""
    out: dict = {}

    def safe(key):
        if stop():
            return STOPPED
        try:
            return fn(key)
        except TmdbError as exc:
            return exc

    with ThreadPoolExecutor(settings.notification_workers, thread_name_prefix="notify") as pool:
        for i in range(0, len(keys), CHUNK):
            if stop():
                return None
            renew_lease(db, token)
            chunk = keys[i : i + CHUNK]
            results = dict(zip(chunk, pool.map(safe, chunk), strict=True))
            if stop():  # results may hold STOPPED: nothing of this chunk is used
                return None
            if on_chunk is not None:
                on_chunk(results)
            out.update(results)
    return out


def _capped(keys: Iterable, stats: dict, name: str) -> list:
    keys = sorted(keys)
    if len(keys) > settings.notification_max_lookups:
        stats[f"{name}_capped"] = len(keys) - settings.notification_max_lookups
        return keys[: settings.notification_max_lookups]
    return keys


def _satisfied(db: Session, wants: dict[int, dict[str, list[int]]]) -> set[int]:
    """Movies whose every candidate user already has a notification with those reasons."""
    have: dict[tuple[str, int], tuple[int, int]] = {}
    ids = list(wants)
    for i in range(0, len(ids), 500):
        for uid, mid, a, w in db.execute(
            select(
                Notification.user_id,
                Notification.movie_id,
                Notification.artist_reason,
                Notification.watchlist_reason,
            ).where(Notification.movie_id.in_(ids[i : i + 500]))
        ):
            have[(uid, mid)] = (a, w)
    db.rollback()
    return {
        mid
        for mid, users in wants.items()
        if all(
            (key := (uid, mid)) in have and have[key][0] >= a and have[key][1] >= w
            for uid, (a, w) in users.items()
        )
    }


def _current_reasons(
    db: Session, movie_id: int, kr_date: str, persons: set[int]
) -> dict[str, list[int]]:
    """Users whose relation exists now and was registered on or before the KR release day
    (KST dates): [artist_reason, watchlist_reason]. Read again under the write lock."""
    out: dict[str, list[int]] = {}
    for uid, at in db.execute(
        select(UserMovieRecord.user_id, UserMovieRecord.bookmarked_at).where(
            UserMovieRecord.movie_id == movie_id, UserMovieRecord.status == "bookmarked"
        )
    ):
        if _kst_day(at) <= kr_date:
            out[uid] = [0, 1]
    if persons:
        for uid, at in db.execute(
            select(FavoriteArtist.user_id, FavoriteArtist.added_at).where(
                FavoriteArtist.person_id.in_(persons)
            )
        ):
            if _kst_day(at) <= kr_date:
                out.setdefault(uid, [0, 0])[0] = 1
    return out


def _upsert(db: Session, user_id: str, movie_id: int, artist: int, watchlist: int) -> None:
    """One row per (user, movie): reasons OR-merged; created_at and read_at never change."""
    stmt = insert(Notification).values(
        id=str(uuid.uuid4()),
        user_id=user_id,
        movie_id=movie_id,
        artist_reason=artist,
        watchlist_reason=watchlist,
        created_at=clock.to_db(clock.now()),
    )
    db.execute(
        stmt.on_conflict_do_update(
            index_elements=["user_id", "movie_id"],
            set_={
                "artist_reason": func.max(Notification.artist_reason, stmt.excluded.artist_reason),
                "watchlist_reason": func.max(
                    Notification.watchlist_reason, stmt.excluded.watchlist_reason
                ),
            },
        )
    )


def _store(
    db: Session, token: str, movie_id: int, kr_date: str, snap: dict | None, persons: set[int]
) -> tuple[int, int]:
    """One short write transaction for one released movie. Returns (created, merged)."""
    begin_immediate(db)
    try:
        check_lease(db, token)
        reasons = _current_reasons(db, movie_id, kr_date, persons)
        if reasons and snap is not None and db.get(Movie, movie_id) is None:
            write_movie_snapshot(db, snap)  # only for a movie someone is notified about
        existing = set(
            db.scalars(select(Notification.user_id).where(Notification.movie_id == movie_id))
        )
        for uid, (artist, watchlist) in reasons.items():
            _upsert(db, uid, movie_id, artist, watchlist)
        db.commit()
    except BaseException:
        db.rollback()  # snapshot and notifications of this movie go together
        raise
    created = len(reasons.keys() - existing)
    return created, len(reasons) - created


def _process(
    db: Session, token: str, start: str, target: str, stats: dict, stop: Callable[[], bool]
) -> bool:
    """Everything left for [start, target]. True only if every remaining target was resolved
    in this run (earlier partial runs of the same target recorded theirs as progress)."""
    complete = True
    watch, fans, prints = _relations(db)
    done = _progress(db, "person", target)  # only valid for the same favorites
    done_persons = {pid for pid in fans if f"{pid}:{prints[pid]}" in done}
    done_movies = {int(m) for m in _progress(db, "movie", target)}  # no KR release in window
    db.rollback()

    todo_persons = fans.keys() - done_persons
    stats["persons"], stats["persons_resumed"] = len(fans), len(fans) - len(todo_persons)
    persons = _capped(todo_persons, stats, "persons")
    complete &= len(persons) == len(todo_persons)
    credits = _lookup(db, token, persons, _credited_movies, stop)
    if credits is None:
        return False
    persons_of: dict[int, set[int]] = defaultdict(set)
    for pid, movies in credits.items():
        if isinstance(movies, TmdbError):
            stats["failed_persons"] += 1
            complete = False
            continue
        for mid in movies:
            persons_of[mid].add(pid)

    wants: dict[int, dict[str, list[int]]] = defaultdict(dict)  # movie -> user -> [a, w]
    for mid, users in watch.items():
        for uid in users:
            wants[mid][uid] = [0, 1]
    for mid, pids in persons_of.items():
        for uid in set().union(*(fans[p] for p in pids)):
            wants[mid].setdefault(uid, [0, 0])[0] = 1
    stats["movies"] = len(wants)
    satisfied = _satisfied(db, wants)
    stats["already_notified"] = len(satisfied)
    todo_movies = wants.keys() - satisfied - done_movies
    stats["movies_resumed"] = len(wants.keys() - satisfied) - len(todo_movies)
    movies = _capped(todo_movies, stats, "movies")
    complete &= len(movies) == len(todo_movies)

    def in_window(kr_date: str | None) -> bool:
        return kr_date is not None and start <= kr_date <= target

    def keep_unreleased(found: dict) -> None:  # never looked up again for this target
        unreleased = [
            m for m, d in found.items() if not isinstance(d, TmdbError) and not in_window(d)
        ]
        mark_progress(db, token, "movie", unreleased, target, stop)

    dates = _lookup(db, token, movies, _kr_date, stop, keep_unreleased)
    if dates is None:
        return False
    stats["release_lookups"] = len(movies)
    resolved = done_movies | satisfied
    released = []
    for mid, kr_date in sorted(dates.items()):
        if isinstance(kr_date, TmdbError):
            stats["failed_releases"] += 1
            complete = False
        elif in_window(kr_date):
            released.append((mid, kr_date))
        else:
            resolved.add(mid)
    stats["released"] = len(released)

    for mid, kr_date in released:
        if stop():
            return False
        persons = persons_of.get(mid, set())
        if not _current_reasons(db, mid, kr_date, persons):  # registered after the release
            db.rollback()
            resolved.add(mid)
            continue
        snap = None
        if db.get(Movie, mid) is None:  # artist films may have no stored snapshot yet
            db.rollback()
            try:
                snap = fetch_movie_snapshot(mid)  # no DB transaction open
            except TmdbError:
                stats["failed_snapshots"] += 1
                complete = False
                continue
            if stop():  # asked to stop during the fetch: start no new write
                return False
        db.rollback()
        try:
            created, merged = _store(db, token, mid, kr_date, snap, persons)
        except SQLAlchemyError:
            log.exception("release notification write failed movie_id=%s", mid)
            stats["failed_writes"] += 1
            complete = False
            continue
        resolved.add(mid)
        stats["created"] += created
        stats["merged"] += merged

    if not complete:  # persons whose every credited movie is resolved are not fetched again
        finished = [
            f"{p}:{prints[p]}"
            for p, m in credits.items()
            if not isinstance(m, TmdbError) and m <= resolved
        ]
        mark_progress(db, token, "person", finished, target, stop)
    return complete


def run(target: str | None = None, stop: Callable[[], bool] = lambda: False) -> Result:
    """One batch run for the KST target date (default: today, fixed for the whole run)."""
    target = target or clock.kst_today()
    with SessionLocal() as db:
        got = acquire_lease(db)
        if got is None:
            return Result("locked", target)
        token, last = got
        if last is not None and last >= target:
            release_lease(db, token)
            return Result("already_done", target)
        result = Result("incomplete", target)
        complete = False
        try:
            if not stop():  # a request before the start writes nothing, not even the window
                start = last if last is not None else _first_start(db, token, target)
                result.window = (start, target)
                complete = _process(db, token, start, target, result.stats, stop)
        except LeaseLost:
            db.rollback()
            result.status = "lease_lost"
            log.warning("release notifications lost the lease target=%s", target)
            return result
        except Exception:
            db.rollback()
            release_lease(db, token)
            raise
        if not complete or stop():  # a request after the last write: the day stays open
            release_lease(db, token)
        elif release_lease(db, token, target):
            result.status = "done"
        else:
            result.status = "lease_lost"
    # Anything but done/already_done is WARNING: it must show up under uvicorn's log config.
    level = logging.INFO if result.status == "done" else logging.WARNING
    log.log(
        level,
        "release notifications %s target=%s window=%s stats=%s",
        result.status,
        target,
        result.window,
        dict(result.stats),
    )
    return result


# --- scheduler ------------------------------------------------------------------------------

RETRY_STATUSES = frozenset({"incomplete", "lease_lost", "error"})


def due_target(last: str | None) -> str | None:
    """Target date the scheduler should run now, or None. From the run hour on it is today;
    before it, a missed yesterday is caught up (first run ever waits for the run hour)."""
    now = clock.now().astimezone(clock.KST)
    today = now.date()
    if now.hour >= settings.notification_run_hour_kst:
        target = today
    elif last is None:
        return None
    else:
        target = today - timedelta(days=1)
    day = target.isoformat()
    return day if last is None or last < day else None


def run_if_due(stop: Callable[[], bool] = lambda: False) -> Result | None:
    with SessionLocal() as db:
        state = db.get(BatchState, JOB)
        last = state.last_success_date if state else None
    target = due_target(last)
    return None if target is None else run(target, stop)


class Scheduler:
    """Daemon thread in the single Web process; the lease still guards every run."""

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if not settings.notification_scheduler_enabled:
            log.info("release notification scheduler disabled")
            return
        if self.running:  # a previous thread has not ended yet: never run two loops
            log.warning("release notification scheduler still running; not started again")
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._loop, name="release-notifications", daemon=True
        )
        self._thread.start()
        log.warning(  # one line at startup, visible under uvicorn's default log level
            "release notification scheduler started (run %02d:00 KST, check every %ss)",
            settings.notification_run_hour_kst,
            settings.notification_check_seconds,
        )

    def stop(self, timeout: float | None = None) -> bool:
        """Ask the loop to stop and wait up to timeout (default SHUTDOWN_WAIT). True once the
        thread has ended. A run cut short starts no new lookup or write and keeps the
        checkpoint unmoved; a thread still in a TMDB call is kept (False), never dropped."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(SHUTDOWN_WAIT if timeout is None else timeout)
            if self._thread.is_alive():
                log.warning("release notification run did not stop in time")
                return False
            self._thread = None
        return True

    def _loop(self) -> None:
        retry_at = 0.0
        while not self._stop.is_set():
            if time.monotonic() >= retry_at:
                try:
                    result = run_if_due(self._stop.is_set)
                    status = result.status if result else "not_due"
                except Exception:  # an outage must never kill the Web process
                    log.exception("release notification run failed")
                    status = "error"
                if status in RETRY_STATUSES:
                    retry_at = time.monotonic() + settings.notification_retry_seconds
            self._stop.wait(settings.notification_check_seconds)


scheduler = Scheduler()


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")
    target = date.fromisoformat(argv[0]).isoformat() if argv else None
    result = run(target)
    print(json.dumps(asdict(result) | {"stats": dict(result.stats)}, ensure_ascii=False))
    return 0 if result.status in ("done", "already_done") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
