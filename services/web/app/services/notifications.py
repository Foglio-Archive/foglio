"""Notification list and read state (03 §10). Reads only SQLite: no TMDB call, so the list
keeps working while TMDB is down. Title and poster come from the stored movie snapshot."""

import math

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core import clock
from app.core.db import begin_immediate
from app.core.errors import ApiError
from app.models import Movie, Notification, User
from app.schemas import notifications as dto
from app.services.movies import DEFAULT_IMAGE_BASE, IMAGE_SIZES, image_url

# The documented TMDB image base, not /configuration: listing must not wait on TMDB.
POSTER_BASES = {"poster": DEFAULT_IMAGE_BASE + IMAGE_SIZES["poster"][1]}

MESSAGES = {
    ("artist",): "좋아하는 아티스트가 참여한 영화가 개봉했어요.",
    ("watchlist",): "관심 영화가 개봉했어요.",
    ("artist", "watchlist"): "관심 영화이자 좋아하는 아티스트가 참여한 작품이 개봉했어요.",
}
NEWEST = (Notification.created_at.desc(), Notification.id.desc())  # id: stable tie-break


def _dto(n: Notification, movie: Movie) -> dto.Notification:
    reasons = tuple(
        r for r, on in (("artist", n.artist_reason), ("watchlist", n.watchlist_reason)) if on
    )
    return dto.Notification(
        id=n.id,
        movie_id=n.movie_id,
        title=movie.title,
        poster_url=image_url(POSTER_BASES, "poster", movie.poster_path),
        reasons=list(reasons),
        message=MESSAGES[reasons],
        created_at=clock.to_api(n.created_at),
        read_at=clock.to_api(n.read_at) if n.read_at else None,
        is_read=n.read_at is not None,
    )


def _unread(db: Session, uid: str) -> int:
    return db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == uid, Notification.read_at.is_(None))
    )


def list_notifications(db: Session, user: User, page: int, page_size: int) -> dto.NotificationPage:
    """Newest first. Counts and items come from one read transaction (one snapshot)."""
    uid = user.id
    mine = Notification.user_id == uid
    total = db.scalar(select(func.count()).select_from(Notification).where(mine))
    unread = _unread(db, uid)
    rows = db.execute(
        select(Notification, Movie)
        .join(Movie, Movie.id == Notification.movie_id)
        .where(mine)
        .order_by(*NEWEST)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    db.rollback()  # end the read transaction
    return dto.NotificationPage(
        items=[_dto(n, m) for n, m in rows],
        page=page,
        page_size=page_size,
        total=total,
        total_pages=math.ceil(total / page_size),
        has_next=page * page_size < total,
        truncated=False,
        unread_count=unread,
    )


def mark_read(db: Session, user: User, notification_id: str) -> dto.Notification:
    """Idempotent: the first read_at is kept. Someone else's or unknown id is 404."""
    uid = user.id
    begin_immediate(db)
    row = db.execute(
        select(Notification, Movie)
        .join(Movie, Movie.id == Notification.movie_id)
        .where(Notification.id == notification_id, Notification.user_id == uid)
        .execution_options(populate_existing=True)
    ).first()
    if row is None:
        db.rollback()
        raise ApiError(404, "NOT_FOUND", "알림을 찾을 수 없습니다.")
    n, movie = row
    if n.read_at is None:
        n.read_at = clock.to_db(clock.now())
    result = _dto(n, movie)  # built under the lock: commit/rollback expire the objects
    db.commit()
    return result


def read_all(db: Session, user: User) -> dto.ReadAllResult:
    """Marks only this user's unread notifications; existing read_at values are untouched."""
    uid = user.id
    begin_immediate(db)
    updated = db.execute(
        update(Notification)
        .where(Notification.user_id == uid, Notification.read_at.is_(None))
        .values(read_at=clock.to_db(clock.now()))
        .execution_options(synchronize_session=False)
    ).rowcount
    unread = _unread(db, uid)
    db.commit()
    return dto.ReadAllResult(unread_count=unread, updated_count=updated)
