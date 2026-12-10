"""Taste report (03 §7, WF-13): plain SQL aggregates over watched rows and stored snapshots.
No TMDB or AI call; only profile image URLs need the (cached, fallback-safe) image bases.

taste_context() is the reusable core for FGL-10 (/internal/report/context): stored values
and the revision, all read inside the caller's single read transaction (one snapshot).
"""

import hashlib
import json

from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app.models import (
    Genre,
    Movie,
    MovieCredit,
    MovieGenre,
    Person,
    UserGenre,
    UserMovieRecord,
    UserProvider,
)
from app.schemas import report as dto
from app.services.movies import image_bases, image_url

TOP_ARTISTS = 3
ARTIST_ROLES = ("director", "actor")
REVISION_VERSION = 1  # bump when the inputs or their meaning change


def _watched(uid: str, year: int | None) -> list:
    where = [UserMovieRecord.user_id == uid, UserMovieRecord.status == "watched"]
    if year is not None:  # KST calendar year of watched_date (YYYY-MM-DD text)
        where += [
            UserMovieRecord.watched_date >= f"{year:04d}-01-01",
            UserMovieRecord.watched_date < f"{year + 1:04d}-01-01",
        ]
    return where


def report_data(db: Session, uid: str, year: int | None) -> dict:
    where = _watched(uid, year)
    # one record per (user, movie) and one movies row each: no join fan-out here
    watched, runtime, known = db.execute(
        select(func.count(), func.coalesce(func.sum(Movie.runtime_minutes), 0),
               func.count(Movie.runtime_minutes))
        .select_from(UserMovieRecord)
        .join(Movie, Movie.id == UserMovieRecord.movie_id)
        .where(*where)
    ).one()  # fmt: skip
    # PK(movie_id, genre_id): each genre counts once per movie
    genre_rows = db.execute(
        select(Genre.id, Genre.name_ko, func.count().label("n"))
        .select_from(UserMovieRecord)
        .join(MovieGenre, MovieGenre.movie_id == UserMovieRecord.movie_id)
        .join(Genre, Genre.id == MovieGenre.genre_id)
        .where(*where)
        .group_by(Genre.id, Genre.name_ko)
        .order_by(func.count().desc(), Genre.id)
    ).all()
    occurrences = sum(n for _, _, n in genre_rows)
    month = func.substr(UserMovieRecord.watched_date, 1, 7)
    months = dict(db.execute(select(month, func.count()).where(*where).group_by(month)).all())
    if year is not None:  # all 12 months, zero-filled (future months too)
        months = {f"{year:04d}-{m:02d}": months.get(f"{year:04d}-{m:02d}", 0) for m in range(1, 13)}
    year_of = func.substr(UserMovieRecord.watched_date, 1, 4)
    years = db.scalars(
        select(year_of).where(*_watched(uid, None)).distinct().order_by(year_of)
    ).all()
    # stored directors + top-10 actors; a person counts once per movie whatever the roles
    films = func.count(distinct(MovieCredit.movie_id))
    top = db.execute(
        select(Person.id, Person.name, Person.original_name, Person.profile_path, films,
               func.group_concat(distinct(MovieCredit.role)))
        .select_from(UserMovieRecord)
        .join(MovieCredit, MovieCredit.movie_id == UserMovieRecord.movie_id)
        .join(Person, Person.id == MovieCredit.person_id)
        .where(*where, MovieCredit.role.in_(ARTIST_ROLES))
        .group_by(Person.id)
        .order_by(films.desc(), Person.name, Person.id)
        .limit(TOP_ARTISTS)
    ).all()  # fmt: skip
    return {
        "year": year,
        "available_years": [int(y) for y in years],
        "watched_count": watched,
        "runtime_minutes": runtime,
        "runtime_known_count": known,
        "genre_count": len(genre_rows),
        "genre_occurrences": occurrences,
        "genres": [
            {"id": gid, "name": name, "count": n, "percentage": round(n * 100 / occurrences, 2)}
            for gid, name, n in genre_rows
        ],
        "monthly": [{"month": m, "count": n} for m, n in sorted(months.items())],
        "top_artists": [
            {
                "id": pid,
                "name": name,
                "original_name": original,
                "profile_path": profile,
                "roles": [r for r in ARTIST_ROLES if r in roles.split(",")],
                "watched_count": n,
            }
            for pid, name, original, profile, n, roles in top
        ],  # fmt: skip
    }


def revision(db: Session, uid: str, year: int | None, data: dict) -> str:
    """Deterministic hash of everything a taste analysis reads: the report itself, the
    period's watched movies with ratings, every watched id (recommendation exclusions),
    preferred genres and subscriptions. Same snapshot in, same value out."""
    rated = db.execute(
        select(UserMovieRecord.movie_id, UserMovieRecord.watched_date, UserMovieRecord.rating_half)
        .where(*_watched(uid, year))
        .order_by(UserMovieRecord.movie_id)
    ).all()
    inputs = {
        "v": REVISION_VERSION,
        "user": uid,
        "year": year,
        "report": data,
        "watched": [list(r) for r in rated],
        "all_watched": sorted(
            db.scalars(select(UserMovieRecord.movie_id).where(*_watched(uid, None)))
        ),
        "genres": sorted(db.scalars(select(UserGenre.genre_id).where(UserGenre.user_id == uid))),
        "providers": sorted(
            db.scalars(select(UserProvider.provider_code).where(UserProvider.user_id == uid))
        ),
    }
    canonical = json.dumps(inputs, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def taste_context(db: Session, uid: str, year: int | None) -> tuple[dict, str]:
    """Report values and revision from one read transaction: no commit in between."""
    data = report_data(db, uid, year)
    return data, revision(db, uid, year, data)


def taste_report(db: Session, uid: str, year: int | None) -> dto.TasteReport:
    data, rev = taste_context(db, uid, year)
    bases = image_bases() if data["top_artists"] else None  # no TMDB call when not needed
    top = [
        dto.TopArtist(
            **{k: v for k, v in a.items() if k != "profile_path"},
            profile_url=image_url(bases, "profile", a["profile_path"]),
        )
        for a in data["top_artists"]
    ]
    return dto.TasteReport(**{**data, "top_artists": top}, revision=rev)
