"""Daily KR release notifications (03 §10, 04 §4.5 / §7) and the in-process scheduler.

One run, for a target KST date fixed at its start:
  lease (BEGIN IMMEDIATE) -> current watchlist / favorite artists (read) -> filmographies and
  KR theatrical dates from TMDB (no DB transaction open, bounded pool, lease renewed per chunk)
  -> per released movie one short write: lease check, snapshot if missing, relations re-read,
  upsert (reasons OR-merged, created_at / read_at kept) -> checkpoint only if nothing failed.

Window: [last success date, target] (the last success day is re-checked so a same-day
registration made after that run still counts; UNIQUE(user_id, movie_id) makes it idempotent),
or only the target day on the first run (no backfill of past releases).

Run by hand (same lease / checkpoint rules): python -m app.jobs.release_notifications [DATE]
"""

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

from sqlalchemy import func, select, update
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
    db.commit()
    return done == 1


def check_lease(db: Session, token: str) -> None:
    """Inside the caller's write transaction: raise LeaseLost unless we still hold the lease."""
    if db.scalar(select(BatchState.job_name).where(*_live(token))) is None:
        raise LeaseLost()


# --- one run --------------------------------------------------------------------------------


@dataclass
class Result:
    status: str  # done | already_done | locked | incomplete | lease_lost
    target: str
    window: tuple[str, str] | None = None
    stats: dict[str, int] = field(default_factory=lambda: defaultdict(int))


def _kst_day(db_time: str) -> str:
    return clock.kst_date(clock.from_db(db_time))


def _relations(db: Session) -> tuple[dict[int, set[str]], dict[int, set[str]]]:
    """Current watchlist users per movie and favorite users per person (one read)."""
    watch: dict[int, set[str]] = defaultdict(set)
    fans: dict[int, set[str]] = defaultdict(set)
    for uid, mid in db.execute(
        select(UserMovieRecord.user_id, UserMovieRecord.movie_id).where(
            UserMovieRecord.status == "bookmarked"
        )
    ):
        watch[mid].add(uid)
    for uid, pid in db.execute(select(FavoriteArtist.user_id, FavoriteArtist.person_id)):
        fans[pid].add(uid)
    db.rollback()  # no read transaction stays open during TMDB calls
    return watch, fans


def _credited_movies(person_id: int) -> set[int]:
    """Movies the person directed or acted in (cached filmography; adult titles excluded)."""
    try:
        films = filmography(person_id)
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
    db: Session, token: str, keys: list, fn: Callable, stop: Callable[[], bool]
) -> dict | None:
    """fn(key) for every key on a bounded pool; a failure is kept as its TmdbError.
    The lease is renewed before each chunk; None when asked to stop."""
    out: dict = {}

    def safe(key):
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
            out.update(zip(chunk, pool.map(safe, chunk), strict=True))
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
    """Everything for [start, target]. True only if every required target was resolved."""
    complete = True
    watch, fans = _relations(db)

    persons = _capped(fans, stats, "persons")
    complete &= len(persons) == len(fans)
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
    stats["persons"], stats["movies"] = len(fans), len(wants)
    satisfied = _satisfied(db, wants)
    stats["already_notified"] = len(satisfied)

    movies = _capped(wants.keys() - satisfied, stats, "movies")
    complete &= len(movies) == len(wants) - len(satisfied)
    dates = _lookup(db, token, movies, _kr_date, stop)
    if dates is None:
        return False
    stats["release_lookups"] = len(movies)
    released = []
    for mid, kr_date in sorted(dates.items()):
        if isinstance(kr_date, TmdbError):
            stats["failed_releases"] += 1
            complete = False
        elif kr_date is not None and start <= kr_date <= target:
            released.append((mid, kr_date))
    stats["released"] = len(released)

    for mid, kr_date in released:
        if stop():
            return False
        persons = persons_of.get(mid, set())
        if not _current_reasons(db, mid, kr_date, persons):  # registered after the release
            db.rollback()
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
        db.rollback()
        try:
            created, merged = _store(db, token, mid, kr_date, snap, persons)
        except SQLAlchemyError:
            log.exception("release notification write failed movie_id=%s", mid)
            stats["failed_writes"] += 1
            complete = False
            continue
        stats["created"] += created
        stats["merged"] += merged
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
        start = target if last is None else last
        result = Result("incomplete", target, (start, target))
        try:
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
        if not complete:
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

    def stop(self, timeout: float = 10.0) -> None:
        """Stops between lookup chunks; a run cut short keeps its checkpoint unmoved."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)
            self._thread = None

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
