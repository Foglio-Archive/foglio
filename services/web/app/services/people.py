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
    sort_movies,
    summary,
    text,
)

ROLE_ORDER = ("actor", "director", "other")  # filmography filters (available_roles)
TAB_ROLES = ("director", "actor")  # person roles shown on detail and favorite cards


def _dedupe(values: list[str]) -> list[str]:
    return list(dict.fromkeys(v for v in values if v))


def credits_body(data: dict) -> dict:
    """Shape check run before caching: cast and crew are lists of objects with a positive
    integer movie id. Anything else is a bad response (502), never an empty filmography."""
    for key in ("cast", "crew"):
        items = data.get(key)
        if not isinstance(items, list):
            raise TmdbBadResponse()
        for item in items:
            if not isinstance(item, dict):
                raise TmdbBadResponse()
            positive_int(item.get("id"))
    return data


def person_body(person_id: int):
    """Shape check for /person/{id}, run before caching."""

    def check(raw: dict) -> dict:
        profile = raw.get("profile_path")
        if (
            positive_int(raw.get("id")) != person_id
            or text(raw.get("name")) is None
            or not (profile is None or isinstance(profile, str))
        ):
            raise TmdbBadResponse()
        return raw

    return check


def roles_of(films: list[dict]) -> list[str]:
    """director / actor from the filmography; other-only people are ["other"]; none = []."""
    have = {r for f in films for r in f["roles"]}
    return [r for r in TAB_ROLES if r in have] or (["other"] if have else [])


def filmography(person_id: int, ttl: int = TTL_DETAIL) -> list[dict]:
    """One entry per movie: {movie, roles, characters, jobs}; adult titles removed (cached).
    ttl=0 reads TMDB fresh and leaves the shared cache alone (release notification batch)."""
    data = tmdb.get(
        f"/person/{person_id}/movie_credits", {"language": LANGUAGE}, ttl, check=credits_body
    )
    by_movie: dict[int, dict] = {}

    def entry(raw: dict) -> dict:
        movie = parse_movie(raw)
        return by_movie.setdefault(
            movie["id"], {"movie": movie, "roles": set(), "characters": [], "jobs": []}
        )

    for raw in data["cast"]:
        item = entry(raw)
        item["roles"].add("actor")
        item["characters"].append(text(raw.get("character")))
    for raw in data["crew"]:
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
    """TMDB /person (cached only once validated); 404 stays TmdbNotFound."""
    return tmdb.get(
        f"/person/{person_id}", {"language": LANGUAGE}, TTL_DETAIL, check=person_body(person_id)
    )


def person_detail(db: Session, user: User, person_id: int) -> dto.PersonDetail:
    raw = fetch_person(person_id)
    films = filmography(person_id)
    available = [r for r in ROLE_ORDER if any(r in f["roles"] for f in films)]
    favorite = db.scalar(
        select(FavoriteArtist.person_id).where(
            FavoriteArtist.user_id == user.id, FavoriteArtist.person_id == person_id
        )
    )
    birthday = text(raw.get("birthday"))
    return dto.PersonDetail(
        id=person_id,
        name=text(raw["name"]),
        original_name=None,  # /person has no original_name; credits carry it per movie
        profile_url=image_url(image_bases(), "profile", raw.get("profile_path")),
        roles=roles_of(films),  # same rule as favorite cards (not known_for_department)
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
