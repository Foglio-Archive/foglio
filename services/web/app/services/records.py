"""Watched (= ticket), watchlist and personal ratings: one user_movie_records row per
(user, movie), watched XOR bookmarked (04. SQLite DB 설계 §4.4, §7).

Writes follow one pattern: TMDB calls (snapshot) happen before any write lock; then one
BEGIN IMMEDIATE transaction re-reads the row, applies the change and commits. Any error
rolls the whole transaction back (snapshot, ticket counter and record together).
"""

import math
import uuid

from sqlalchemy import case, delete, func, select, update
from sqlalchemy.orm import Session

from app.clients.tmdb import TmdbError, TmdbNotFound
from app.core import clock
from app.core.db import begin_immediate
from app.core.errors import ApiError
from app.models import Genre, Movie, MovieCredit, MovieGenre, Person, User, UserMovieRecord
from app.schemas import movies as movie_dto
from app.schemas import records as dto
from app.services.movies import (
    _flatrate_match,
    _pool,
    _safe,
    availability,
    flatrate_ids,
    image_bases,
    image_url,
    kr_watch_providers,
    page_of,
    parse_csv_codes,
    provider_codes_by_id,
    subscribed_codes,
    summary,
)
from app.services.snapshots import fetch_movie_snapshot, write_movie_snapshot

WATCHED, BOOKMARKED = "watched", "bookmarked"


def _watch_required() -> ApiError:
    return ApiError(409, "WATCH_REQUIRED", "관람한 영화에만 별점을 남길 수 있습니다.")


def _already_watched() -> ApiError:
    return ApiError(409, "ALREADY_WATCHED", "이미 관람한 영화입니다.")


def record_dto(movie_id: int, rec: UserMovieRecord | None) -> dto.MovieRecord:
    watched = rec is not None and rec.status == WATCHED
    return dto.MovieRecord(
        movie_id=movie_id,
        watched=watched,
        bookmarked=rec is not None and rec.status == BOOKMARKED,
        ticket_id=rec.ticket_id if watched else None,
        ticket_number=f"{rec.ticket_number:06d}" if watched else None,
        watched_date=rec.watched_date if watched else None,
        personal_rating=rec.rating_half / 2 if watched and rec.rating_half else None,
    )


def _row(db: Session, user_id: str, movie_id: int) -> UserMovieRecord | None:
    return db.get(UserMovieRecord, (user_id, movie_id), populate_existing=True)


def _snapshot(db: Session, movie_id: int) -> dict | None:
    """Fresh TMDB snapshot, fetched with no DB lock held. Not found (or adult) is 404.

    If TMDB is failing but the movie is already stored (an earlier verified snapshot),
    returns None: the stored snapshot is kept as is and the write can still proceed.
    """
    try:
        return fetch_movie_snapshot(movie_id)
    except TmdbNotFound:
        raise
    except TmdbError:
        if db.get(Movie, movie_id) is None:
            raise
        return None


def _locked_user(db: Session, user_id: str) -> User:
    begin_immediate(db)
    owner = db.get(User, user_id, populate_existing=True)
    if owner is None:  # account gone while TMDB was being called
        db.rollback()
        raise ApiError(401, "AUTH_REQUIRED", "로그인이 필요합니다.")
    return owner


# --- watched / ticket -----------------------------------------------------------------------


def put_watched(db: Session, user: User, movie_id: int) -> dto.MovieRecord:
    uid = user.id  # begin_immediate() expires `user`; keep the id as a plain value
    rec = _row(db, uid, movie_id)
    if rec is not None and rec.status == WATCHED:
        return record_dto(movie_id, rec)  # idempotent: no TMDB call, ticket kept
    snap = _snapshot(db, movie_id)

    owner = _locked_user(db, uid)
    rec = _row(db, uid, movie_id)  # re-check under the write lock (concurrent PUT)
    if rec is not None and rec.status == WATCHED:
        found = record_dto(movie_id, rec)  # built under the lock: rollback expires `rec`
        db.rollback()
        return found
    if snap is not None:
        write_movie_snapshot(db, snap)
    number = owner.next_ticket_no  # numbers are never reused, even after a delete
    owner.next_ticket_no = number + 1
    now = clock.now()
    fields = {
        "status": WATCHED,
        "bookmarked_at": None,
        "ticket_id": str(uuid.uuid4()),
        "ticket_number": number,
        "watched_at": clock.to_db(now),
        "watched_date": clock.kst_date(now),
        "rating_half": None,
        "updated_at": clock.to_db(now),
    }
    if rec is None:
        rec = UserMovieRecord(user_id=uid, movie_id=movie_id, **fields)
        db.add(rec)
    else:  # bookmarked -> watched
        for key, value in fields.items():
            setattr(rec, key, value)
    db.commit()
    return record_dto(movie_id, rec)


def delete_watched(db: Session, user: User, movie_id: int) -> None:
    """Removes the ticket and its rating; a bookmark is not restored. Repeats are no-ops."""
    uid = user.id
    begin_immediate(db)
    db.execute(
        delete(UserMovieRecord).where(
            UserMovieRecord.user_id == uid,
            UserMovieRecord.movie_id == movie_id,
            UserMovieRecord.status == WATCHED,
        )
    )
    db.commit()


def _set_rating(db: Session, uid: str, movie_id: int, half: int | None) -> int:
    begin_immediate(db)
    result = db.execute(
        update(UserMovieRecord)
        .where(
            UserMovieRecord.user_id == uid,
            UserMovieRecord.movie_id == movie_id,
            UserMovieRecord.status == WATCHED,
        )
        .values(rating_half=half, updated_at=clock.to_db(clock.now()))
        .execution_options(synchronize_session=False)
    )
    return result.rowcount


def put_rating(db: Session, user: User, movie_id: int, rating: float) -> dto.MovieRecord:
    uid = user.id
    if not _set_rating(db, uid, movie_id, round(rating * 2)):
        db.rollback()
        raise _watch_required()
    found = record_dto(movie_id, _row(db, uid, movie_id))  # under the lock, before commit
    db.commit()
    return found


def delete_rating(db: Session, user: User, movie_id: int) -> None:
    _set_rating(db, user.id, movie_id, None)  # no watched row / no rating: still 204
    db.commit()


# --- watchlist ------------------------------------------------------------------------------


def put_watchlist(db: Session, user: User, movie_id: int) -> dto.MovieRecord:
    uid = user.id
    rec = _row(db, uid, movie_id)
    if rec is not None and rec.status == WATCHED:
        raise _already_watched()
    if rec is not None:
        return record_dto(movie_id, rec)  # first bookmarked_at kept
    snap = _snapshot(db, movie_id)

    _locked_user(db, uid)
    rec = _row(db, uid, movie_id)
    if rec is not None:  # concurrent PUT won: answer with what the lock saw
        found = None if rec.status == WATCHED else record_dto(movie_id, rec)
        db.rollback()
        if found is None:
            raise _already_watched()
        return found
    if snap is not None:
        write_movie_snapshot(db, snap)
    now = clock.to_db(clock.now())
    rec = UserMovieRecord(
        user_id=uid, movie_id=movie_id, status=BOOKMARKED, bookmarked_at=now, updated_at=now
    )
    db.add(rec)
    db.commit()
    return record_dto(movie_id, rec)


def delete_watchlist(db: Session, user: User, movie_id: int) -> None:
    uid = user.id
    begin_immediate(db)
    db.execute(
        delete(UserMovieRecord).where(
            UserMovieRecord.user_id == uid,
            UserMovieRecord.movie_id == movie_id,
            UserMovieRecord.status == BOOKMARKED,
        )
    )
    db.commit()


# --- reads (DB snapshots only for movie data; TMDB only for watchlist OTT) -------------------

# TMDB rating of a stored movie; no votes = unrated (sorted last, like /api/movies).
_TMDB_RATING = case((Movie.vote_count > 0, Movie.rating_10), else_=None)


def _movie_dicts(db: Session, movies: list[Movie]) -> dict[int, dict]:
    """Stored snapshots in the shape movies.summary() expects."""
    genres: dict[int, list[int]] = {m.id: [] for m in movies}
    rows = db.execute(
        select(MovieGenre.movie_id, MovieGenre.genre_id)
        .where(MovieGenre.movie_id.in_(genres))
        .order_by(MovieGenre.movie_id, MovieGenre.position)
    )
    for movie_id, genre_id in rows:
        genres[movie_id].append(genre_id)
    return {
        m.id: {
            "id": m.id,
            "title": m.title,
            "original_title": m.original_title,
            "release_date": m.release_date,
            "poster_path": m.poster_path,
            "backdrop_path": m.backdrop_path,
            "genre_ids": genres[m.id],
            "vote_average": m.rating_10 or 0.0,
            "vote_count": m.vote_count if m.rating_10 is not None else 0,
            "popularity": m.popularity or 0.0,
        }
        for m in movies
    }


def _mine(rec: UserMovieRecord) -> dict[int, tuple[bool, bool, float | None]]:
    rating = rec.rating_half / 2 if rec.rating_half else None
    return {rec.movie_id: (rec.status == WATCHED, rec.status == BOOKMARKED, rating)}


WATCHED_ORDER = {
    "recent": (UserMovieRecord.watched_date.desc(), UserMovieRecord.watched_at.desc()),
    "oldest": (UserMovieRecord.watched_date.asc(), UserMovieRecord.watched_at.asc()),
    "personal_rating": (UserMovieRecord.rating_half.desc().nulls_last(),),
    "tmdb_rating": (_TMDB_RATING.desc().nulls_last(),),
}
RECENT = (UserMovieRecord.watched_date.desc(), UserMovieRecord.watched_at.desc())


def list_watched(db: Session, user: User, sort: str, page: int, page_size: int) -> dto.WatchedPage:
    """Archive and ticket/poster collection. Ties: latest watch first, then movie id."""
    where = (UserMovieRecord.user_id == user.id, UserMovieRecord.status == WATCHED)
    total = db.scalar(select(func.count()).select_from(UserMovieRecord).where(*where))
    order = (*WATCHED_ORDER[sort], *RECENT, UserMovieRecord.movie_id)
    rows = db.execute(
        select(UserMovieRecord, Movie)
        .join(Movie, Movie.id == UserMovieRecord.movie_id)
        .where(*where)
        .order_by(*order)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    movies = [m for _, m in rows]
    shaped = _movie_dicts(db, movies)
    bases = image_bases()
    directors: dict[int, list[movie_dto.PersonSummary]] = {m.id: [] for m in movies}
    for movie_id, person in db.execute(
        select(MovieCredit.movie_id, Person)
        .join(Person, Person.id == MovieCredit.person_id)
        .where(MovieCredit.movie_id.in_(directors), MovieCredit.role == "director")
        .order_by(MovieCredit.movie_id, Person.id)
    ):
        directors[movie_id].append(
            movie_dto.PersonSummary(
                id=person.id,
                name=person.name,
                original_name=person.original_name,
                profile_url=image_url(bases, "profile", person.profile_path),
                roles=["director"],
            )
        )
    names = dict(db.execute(select(Genre.id, Genre.name_en)).all())
    items = [
        dto.WatchedItem(
            movie=summary(shaped[m.id], bases, _mine(rec)),
            record=record_dto(m.id, rec),
            runtime_minutes=m.runtime_minutes,
            directors=directors[m.id],
            primary_genre_id=m.primary_genre_id,
            primary_genre_name_en=names.get(m.primary_genre_id),
        )
        for rec, m in rows
    ]
    return dto.WatchedPage(
        items=items,
        page=page,
        page_size=page_size,
        total=total,
        total_pages=math.ceil(total / page_size),
        has_next=page * page_size < total,
        truncated=False,
        collection_total=total,  # no filters yet (year / q are P1, not implemented)
    )


WATCHLIST_ORDER = {
    "recent": (UserMovieRecord.bookmarked_at.desc(),),
    "title": (Movie.title.asc(),),
    "rating": (_TMDB_RATING.desc().nulls_last(), UserMovieRecord.bookmarked_at.desc()),
    "release_desc": (Movie.release_date.desc().nulls_last(),),
}


def list_watchlist(
    db: Session,
    user: User,
    *,
    scope: str,
    provider_codes: str | None,
    sort: str,
    page: int,
    page_size: int,
) -> movie_dto.Page[dto.WatchlistItem]:
    provider_ids = flatrate_ids(db, user, scope, parse_csv_codes(provider_codes, "provider_codes"))
    if provider_ids == []:  # my OTT with no usable subscription: nothing can match
        return movie_dto.Page[dto.WatchlistItem](**page_of([], page, page_size, truncated=False))
    rows = db.execute(
        select(UserMovieRecord, Movie)
        .join(Movie, Movie.id == UserMovieRecord.movie_id)
        .where(UserMovieRecord.user_id == user.id, UserMovieRecord.status == BOOKMARKED)
        .order_by(*WATCHLIST_ORDER[sort], UserMovieRecord.movie_id)
    ).all()
    failed = False
    if provider_ids is not None:  # my OTT: per-title KR flatrate, same rule as FGL-05
        wanted = set(provider_ids)
        # ponytail: checks every bookmarked title (1 h cache each); page the checks if
        # watchlists grow to hundreds of titles.
        checks = list(_pool.map(lambda r: _safe(_flatrate_match, r[1].id, wanted), rows))
        errors = [c for c in checks if isinstance(c, TmdbError)]
        if errors and len(errors) == len(checks):
            raise errors[0]  # nothing verified: an outage, not "nothing on your OTT"
        failed = bool(errors)
        rows = [row for row, ok in zip(rows, checks, strict=True) if ok is True]
    fields = page_of(rows, page, page_size, truncated=failed)
    shown = fields.pop("items")
    shaped = _movie_dicts(db, [m for _, m in shown])
    offers = list(_pool.map(lambda r: _safe(kr_watch_providers, r[1].id), shown))
    bases = image_bases()
    codes, subscribed = provider_codes_by_id(db), subscribed_codes(db, user)
    items = []
    for (rec, m), offer in zip(shown, offers, strict=True):
        providers, status = availability(offer, codes, subscribed, bases)
        items.append(
            dto.WatchlistItem(
                movie=summary(shaped[m.id], bases, _mine(rec)),
                bookmarked_at=clock.to_api(rec.bookmarked_at),
                providers=providers,
                providers_status=status,
            )
        )
    return movie_dto.Page[dto.WatchlistItem](items=items, **fields)
