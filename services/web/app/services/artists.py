"""Favorite artists (03 §6, WF-14). Roles and watched counts come from the TMDB
filmography (cached), never from the 10-actor movie_credits snapshot."""

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.clients.tmdb import TmdbBadResponse, TmdbError
from app.core import clock
from app.core.db import begin_immediate
from app.models import FavoriteArtist, Person, User, UserMovieRecord
from app.schemas import artists as dto
from app.schemas.movies import PersonSummary
from app.services.movies import _pool, _safe, image_bases, image_url, page_of, text
from app.services.people import fetch_person, filmography
from app.services.records import _locked_user

TAB_ROLES = ("director", "actor")  # tabs; a person with only other roles is in "all" only


def roles_of(films: list[dict]) -> list[str]:
    have = {r for f in films for r in f["roles"]}
    return [r for r in TAB_ROLES if r in have] or (["other"] if have else [])


def _watched(db: Session, uid: str) -> set[int]:
    return set(
        db.scalars(
            select(UserMovieRecord.movie_id).where(
                UserMovieRecord.user_id == uid, UserMovieRecord.status == "watched"
            )
        )
    )


def _artist(person: Person, added_at: str, films: list[dict], watched: set[int], bases):
    return dto.FavoriteArtist(
        person=PersonSummary(
            id=person.id,
            name=person.name,
            original_name=person.original_name,
            profile_url=image_url(bases, "profile", person.profile_path),
            roles=roles_of(films),
        ),
        added_at=clock.to_api(added_at),
        watched_count=len(watched & {f["movie"]["id"] for f in films}),
    )


def put_artist(db: Session, user: User, person_id: int) -> dto.FavoriteArtist:
    uid = user.id  # begin_immediate() expires `user`
    raw = fetch_person(person_id)  # TMDB first, no DB lock held
    films = filmography(person_id)
    name = text(raw.get("name"))
    if name is None:
        raise TmdbBadResponse()
    bases = image_bases()

    _locked_user(db, uid)
    now = clock.to_db(clock.now())
    person = db.get(Person, person_id, populate_existing=True)
    if person is None:
        person = Person(id=person_id, name=name, original_name=None)
        db.add(person)
    person.name = name  # /person has no original_name: keep the one from movie credits
    person.profile_path = text(raw.get("profile_path"))
    person.metadata_updated_at = now
    db.flush()  # person row before the favorite (FK)
    fav = db.get(FavoriteArtist, (uid, person_id), populate_existing=True)
    if fav is None:  # repeats keep the first added_at
        fav = FavoriteArtist(user_id=uid, person_id=person_id, added_at=now)
        db.add(fav)
    result = _artist(person, fav.added_at, films, _watched(db, uid), bases)  # under the lock
    db.commit()
    return result


def delete_artist(db: Session, user: User, person_id: int) -> None:
    """Only the favorite row; people, credits and records stay. Repeats are no-ops."""
    uid = user.id
    begin_immediate(db)
    db.execute(
        delete(FavoriteArtist).where(
            FavoriteArtist.user_id == uid, FavoriteArtist.person_id == person_id
        )
    )
    db.commit()


SORTS = {  # applied right to left (stable sorts); person id is the final tie-break
    "recent": (("added", True),),
    "name": (("name", False), ("added", True)),
    "watched_count": (("watched", True), ("added", True)),
}


def list_artists(
    db: Session, user: User, *, role: str, sort: str, page: int, page_size: int
) -> dto.ArtistPage:
    uid = user.id
    rows = db.execute(
        select(FavoriteArtist.added_at, Person)
        .join(Person, Person.id == FavoriteArtist.person_id)
        .where(FavoriteArtist.user_id == uid)
    ).all()
    watched = _watched(db, uid)
    # ponytail: one filmography per favorite (30 min cache, shared 8-worker pool); page or
    # precompute if users keep hundreds of favorites.
    films = list(_pool.map(lambda r: _safe(filmography, r[1].id), rows))
    for f in films:
        if isinstance(f, TmdbError):
            raise f  # unknown filmography: never report it as 0 watched / no roles
    bases = image_bases()
    # (stored added_at with microseconds for ordering, response item)
    pairs = [
        (added, _artist(p, added, f, watched, bases))
        for (added, p), f in zip(rows, films, strict=True)
    ]
    counts = dto.ArtistCounts(
        all=len(pairs),
        director=sum("director" in a.person.roles for _, a in pairs),
        actor=sum("actor" in a.person.roles for _, a in pairs),
    )
    if role != "all":
        pairs = [pair for pair in pairs if role in pair[1].person.roles]
    keys = {
        "added": lambda pair: pair[0],
        "name": lambda pair: pair[1].person.name,
        "watched": lambda pair: pair[1].watched_count,
    }
    pairs.sort(key=lambda pair: pair[1].person.id)
    for key, reverse in reversed(SORTS[sort]):
        pairs.sort(key=keys[key], reverse=reverse)
    items = [a for _, a in pairs]
    return dto.ArtistPage(**page_of(items, page, page_size, truncated=False), counts=counts)
