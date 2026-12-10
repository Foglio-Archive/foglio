"""TMDB snapshots in SQLite (movies, people, movie_genres, movie_credits) for later features
(watched/ticket, favourite artists). Read APIs never call this: browsing writes nothing.

Fetch happens outside any DB transaction; the store is one short BEGIN IMMEDIATE write.
Only a complete fetch (movie + credits + KR release) is stored, so a partial upstream
failure can never wipe an existing snapshot.
"""

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.db import begin_immediate
from app.models import Genre, Movie, MovieCredit, MovieGenre, Person
from app.services.movies import kr_release, movie_base, parse_movie, people_of, text


def fetch_movie_snapshot(movie_id: int) -> dict:
    """All TMDB data for one movie snapshot; raises TmdbError unless every part succeeded."""
    base = movie_base(movie_id)
    movie = parse_movie(base)
    directors, cast = people_of(base["credits"])
    kr_date, certification = kr_release(movie_id)
    runtime = base.get("runtime")
    return {
        "movie": {
            "id": movie["id"],
            "title": movie["title"],
            "original_title": movie["original_title"],
            "release_date": movie["release_date"],
            "kr_release_date": kr_date,
            "poster_path": movie["poster_path"],
            "backdrop_path": movie["backdrop_path"],
            "overview": text(base.get("overview")),
            "runtime_minutes": runtime if isinstance(runtime, int) and runtime > 0 else None,
            "rating_10": min(max(movie["vote_average"], 0.0), 10.0),
            "vote_count": movie["vote_count"],
            "popularity": movie["popularity"],
            "certification": certification,
        },
        "genre_ids": movie["genre_ids"],
        "people": [
            {
                "id": p["id"],
                "name": text(p.get("name")) or text(p.get("original_name")) or "",
                "original_name": text(p.get("original_name")),
                "profile_path": p.get("profile_path"),
            }
            for p in {p["id"]: p for p in directors + cast}.values()
        ],
        "credits": [(d["id"], "director", None) for d in directors]
        + [(c["id"], "actor", c["order"]) for c in cast],
    }


def store_movie_snapshot(db: Session, snap: dict) -> None:
    """Upsert the movie and people; replace its genres and credits. Idempotent, atomic."""
    begin_immediate(db)
    write_movie_snapshot(db, snap)
    db.commit()


def write_movie_snapshot(db: Session, snap: dict) -> None:
    """The snapshot writes inside the caller's write transaction (caller commits or rolls
    back, so a failure later in that transaction undoes the snapshot too)."""
    now = clock.to_db(clock.now())
    known = set(db.scalars(select(Genre.id).where(Genre.id.in_(snap["genre_ids"]))))
    genre_ids = [g for g in snap["genre_ids"] if g in known]
    for person in snap["people"]:
        db.merge(Person(**person, metadata_updated_at=now))
    db.merge(
        Movie(
            **snap["movie"],
            primary_genre_id=genre_ids[0] if genre_ids else None,
            metadata_updated_at=now,
        )
    )
    movie_id = snap["movie"]["id"]
    db.flush()  # movie and people rows exist before the relation rows (FK)
    db.execute(delete(MovieGenre).where(MovieGenre.movie_id == movie_id))
    db.execute(delete(MovieCredit).where(MovieCredit.movie_id == movie_id))
    db.add_all(
        MovieGenre(movie_id=movie_id, genre_id=g, position=i) for i, g in enumerate(genre_ids)
    )
    db.add_all(
        MovieCredit(movie_id=movie_id, person_id=pid, role=role, cast_order=order)
        for pid, role, order in dict.fromkeys(snap["credits"])
    )
    db.flush()


def refresh_movie_snapshot(db: Session, movie_id: int) -> None:
    """Fetch (no DB lock held) then store. Raises TmdbError and keeps the old snapshot."""
    snap = fetch_movie_snapshot(movie_id)
    store_movie_snapshot(db, snap)
