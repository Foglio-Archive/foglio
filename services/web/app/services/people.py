"""Person detail and filmography (03 §6). Cast and crew are merged per movie id."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients.tmdb import LANGUAGE, TTL_DETAIL, TmdbBadResponse, tmdb
from app.models import FavoriteArtist, User
from app.schemas import movies as dto
from app.services.movies import (
    image_bases,
    image_url,
    page_of,
    parse_movie,
    personal_fields,
    positive_int,
    results,
    sort_movies,
    summary,
    text,
)

ROLE_ORDER = ("actor", "director", "other")
DEPARTMENT_ROLE = {"Acting": "actor", "Directing": "director"}


def _dedupe(values: list[str]) -> list[str]:
    return list(dict.fromkeys(v for v in values if v))


def filmography(person_id: int) -> list[dict]:
    """One entry per movie: {movie, roles, characters, jobs}; adult titles removed (cached)."""
    data = tmdb.get(f"/person/{person_id}/movie_credits", {"language": LANGUAGE}, TTL_DETAIL)
    by_movie: dict[int, dict] = {}

    def entry(raw: dict) -> dict:
        movie = parse_movie(raw)
        return by_movie.setdefault(
            movie["id"], {"movie": movie, "roles": set(), "characters": [], "jobs": []}
        )

    for raw in results(data, "cast"):
        item = entry(raw)
        item["roles"].add("actor")
        item["characters"].append(text(raw.get("character")))
    for raw in results(data, "crew"):
        item = entry(raw)
        job = text(raw.get("job"))
        item["roles"].add("director" if job == "Director" else "other")
        item["jobs"].append(job)
    return [
        {
            "movie": item["movie"],
            "roles": [r for r in ROLE_ORDER if r in item["roles"]],
            "characters": _dedupe(item["characters"]),
            "jobs": _dedupe(item["jobs"]),
        }
        for item in by_movie.values()
        if not item["movie"]["adult"]
    ]


def fetch_person(person_id: int) -> dict:
    """TMDB /person (cached); 404 stays TmdbNotFound, a mismatched id is a bad response."""
    raw = tmdb.get(f"/person/{person_id}", {"language": LANGUAGE}, TTL_DETAIL)
    if positive_int(raw.get("id")) != person_id:
        raise TmdbBadResponse()
    return raw


def person_detail(db: Session, user: User, person_id: int) -> dto.PersonDetail:
    raw = fetch_person(person_id)
    films = filmography(person_id)
    available = [r for r in ROLE_ORDER if any(r in f["roles"] for f in films)]
    primary = DEPARTMENT_ROLE.get(raw.get("known_for_department"), "other")
    favorite = db.scalar(
        select(FavoriteArtist.person_id).where(
            FavoriteArtist.user_id == user.id, FavoriteArtist.person_id == person_id
        )
    )
    birthday = text(raw.get("birthday"))
    return dto.PersonDetail(
        id=person_id,
        name=text(raw.get("name")) or "",
        original_name=None,  # /person has no original_name; credits carry it per movie
        profile_url=image_url(image_bases(), "profile", raw.get("profile_path")),
        roles=[primary],
        birthday=birthday if birthday and len(birthday) == 10 else None,
        birthplace=text(raw.get("place_of_birth")),
        biography=text(raw.get("biography")),
        favorite=favorite is not None,
        available_roles=available,
    )


def person_movies(
    db: Session,
    user: User,
    person_id: int,
    *,
    role: str,
    watched: str,
    sort: str,
    page: int,
    page_size: int,
) -> dto.Page[dto.FilmographyItem]:
    films = filmography(person_id)
    if role != "all":
        films = [f for f in films if role in f["roles"]]
    mine = personal_fields(db, user.id, (f["movie"]["id"] for f in films))
    if watched != "all":  # personal filter before pagination
        want = watched == "yes"
        films = [f for f in films if mine.get(f["movie"]["id"], (False,))[0] is want]
    order = {m["id"]: i for i, m in enumerate(sort_movies([f["movie"] for f in films], sort))}
    films.sort(key=lambda f: order[f["movie"]["id"]])
    fields = page_of(films, page, page_size, truncated=False)
    bases = image_bases()
    items = [
        dto.FilmographyItem(
            movie=summary(f["movie"], bases, mine),
            roles=f["roles"],
            characters=f["characters"],
            jobs=f["jobs"],
        )
        for f in fields["items"]
    ]
    return dto.Page(**{**fields, "items": items})
