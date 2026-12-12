"""Movie search, detail and similar movies from TMDB, merged with per-user records from SQLite.

Shared TMDB data (cached, user-free) and personal fields (DB, per request) are kept apart:
only the former goes into the process cache.
"""

import json
import math
import re
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients.tmdb import (
    LANGUAGE,
    REGION,
    TTL_DETAIL,
    TTL_LIST,
    TTL_META,
    TTL_RELEASE_OTT,
    TmdbBadResponse,
    TmdbError,
    TmdbNotFound,
    tmdb,
)
from app.core.cache import cache
from app.core.config import settings
from app.core.errors import ApiError
from app.models import Genre, Provider, User, UserMovieRecord, UserProvider
from app.schemas import movies as dto

# --- images (03 §11: secure_base_url + allowed size + validated path) ----------------------

DEFAULT_IMAGE_BASE = "https://image.tmdb.org/t/p/"
IMAGE_SIZES = {  # kind -> (configuration key, preferred size)
    "poster": ("poster_sizes", "w342"),
    "backdrop": ("backdrop_sizes", "w780"),
    "profile": ("profile_sizes", "w185"),
    "logo": ("logo_sizes", "w92"),
}
_IMAGE_PATH = re.compile(r"^/[A-Za-z0-9_-]{1,100}\.(?:jpg|jpeg|png|svg|webp)$")
_IMAGE_BASE = re.compile(r"^https://image\.tmdb\.org/t/p/$")


def image_bases() -> dict[str, str]:
    """kind -> URL prefix from /configuration (24 h cache); documented defaults if unavailable."""
    fallback = {kind: DEFAULT_IMAGE_BASE + size for kind, (_, size) in IMAGE_SIZES.items()}
    try:
        images = tmdb.get("/configuration", ttl=TTL_META).get("images")
    except TmdbError:
        return fallback
    if not isinstance(images, dict) or not _IMAGE_BASE.match(str(images.get("secure_base_url"))):
        return fallback
    bases = {}
    for kind, (key, preferred) in IMAGE_SIZES.items():
        sizes = images.get(key) if isinstance(images.get(key), list) else []
        size = preferred if preferred in sizes else "original"
        bases[kind] = images["secure_base_url"] + size
    return bases


def image_url(bases: dict[str, str], kind: str, path: Any) -> str | None:
    """Only TMDB-issued file paths become URLs; anything else is null (no user URLs)."""
    return bases[kind] + path if isinstance(path, str) and _IMAGE_PATH.match(path) else None


# --- parsing TMDB movie objects into cacheable dicts ----------------------------------------

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
RATING_MIN_VOTES = 20  # 03 §4.1: rating sort ignores movies with fewer votes (put last)


def positive_int(value: Any) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    raise TmdbBadResponse()


def text(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def number(value: Any) -> float:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else 0.0


def results(data: dict, key: str = "results") -> list[dict]:
    items = data.get(key)
    if not isinstance(items, list):
        raise TmdbBadResponse()
    return [item for item in items if isinstance(item, dict)]


def parse_movie(raw: dict) -> dict:
    """User-free movie fields (safe to cache). Raises TmdbBadResponse without a valid id."""
    release_date = raw.get("release_date")
    release_date = (
        release_date if isinstance(release_date, str) and _DATE.match(release_date) else None
    )
    genre_ids = raw.get("genre_ids")
    if genre_ids is None and isinstance(raw.get("genres"), list):
        genre_ids = [g.get("id") for g in raw["genres"] if isinstance(g, dict)]
    vote_count = raw.get("vote_count") if isinstance(raw.get("vote_count"), int) else 0
    title = text(raw.get("title")) or text(raw.get("original_title")) or ""
    return {
        "id": positive_int(raw.get("id")),
        "title": title,
        "original_title": text(raw.get("original_title")) or title,
        "release_date": release_date,
        "poster_path": raw.get("poster_path"),
        "backdrop_path": raw.get("backdrop_path"),
        "genre_ids": [g for g in genre_ids or [] if isinstance(g, int) and g > 0],
        "vote_average": number(raw.get("vote_average")),
        "vote_count": max(vote_count, 0),
        "popularity": number(raw.get("popularity")),
        "adult": raw.get("adult") is True,
        "overview": text(raw.get("overview")),  # internal: quality checks (not in MovieSummary)
    }


def rating5(movie: dict) -> float | None:
    """TMDB 10-point average -> 5-point, one decimal (half up); no votes -> null."""
    if movie["vote_count"] <= 0:
        return None
    value = Decimal(str(movie["vote_average"])) / 2
    return float(value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


Personal = dict[int, tuple[bool, bool, float | None]]


def personal_fields(db: Session, user_id: str, movie_ids: Iterable[int]) -> Personal:
    """watched / bookmarked / personal_rating for many movies in one query (no N+1)."""
    ids = list(set(movie_ids))
    if not ids:
        return {}
    rows = db.execute(
        select(UserMovieRecord.movie_id, UserMovieRecord.status, UserMovieRecord.rating_half).where(
            UserMovieRecord.user_id == user_id, UserMovieRecord.movie_id.in_(ids)
        )
    )
    return {
        movie_id: (status == "watched", status == "bookmarked", half / 2 if half else None)
        for movie_id, status, half in rows
    }


def summary(movie: dict, bases: dict[str, str], mine: Personal) -> dto.MovieSummary:
    watched, bookmarked, personal_rating = mine.get(movie["id"], (False, False, None))
    return dto.MovieSummary(
        id=movie["id"],
        title=movie["title"],
        original_title=movie["original_title"],
        release_date=movie["release_date"],
        release_year=int(movie["release_date"][:4]) if movie["release_date"] else None,
        poster_url=image_url(bases, "poster", movie["poster_path"]),
        backdrop_url=image_url(bases, "backdrop", movie["backdrop_path"]),
        genre_ids=movie["genre_ids"],
        rating=rating5(movie),
        vote_count=movie["vote_count"],
        popularity=movie["popularity"],
        watched=watched,
        bookmarked=bookmarked,
        personal_rating=personal_rating,
    )


def summaries(db: Session, user: User, movies: list[dict]) -> list[dto.MovieSummary]:
    bases = image_bases()
    mine = personal_fields(db, user.id, (m["id"] for m in movies))
    return [summary(m, bases, mine) for m in movies]


def sort_movies(movies: list[dict], sort: str) -> list[dict]:
    """Server-side sort; ties by movie id; missing release date / too few votes go last."""
    movies = sorted(movies, key=lambda m: m["id"])
    if sort == "popular":
        return sorted(movies, key=lambda m: -m["popularity"])
    if sort == "rating":
        rated = [m for m in movies if m["vote_count"] >= RATING_MIN_VOTES]
        unrated = [m for m in movies if m["vote_count"] < RATING_MIN_VOTES]
        return sorted(rated, key=lambda m: -m["vote_average"]) + unrated
    dated = [m for m in movies if m["release_date"]]
    undated = [m for m in movies if not m["release_date"]]
    return sorted(dated, key=lambda m: m["release_date"], reverse=sort == "release_desc") + undated


# --- pages ----------------------------------------------------------------------------------

TMDB_PAGE_SIZE = 20
TMDB_MAX_PAGE = 500  # TMDB rejects page > 500
MAX_UPSTREAM_PAGES = 5  # 03 §4.1: composite searches scan at most 5 upstream pages
# ponytail: plain lists page within TMDB's first 25 pages (500 titles) because deduping needs
# every earlier page; raise it if users page that deep (cost: up to this many calls per miss).
LIST_MAX_PAGES = 25


def page_of(items: list, page: int, page_size: int, truncated: bool) -> dict:
    """Paginate a fully known candidate list (search post-processing, filmography)."""
    start = (page - 1) * page_size
    total = None if truncated else len(items)
    return {
        "items": items[start : start + page_size],
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": None if total is None else math.ceil(total / page_size),
        "has_next": start + page_size < len(items),
        "truncated": truncated,
    }


def unique_movies(movies: Iterable[dict]) -> list[dict]:
    """Drop adult titles and repeated ids (first occurrence wins, order kept)."""
    seen: set[int] = set()
    return [m for m in movies if not m["adult"] and not (m["id"] in seen or seen.add(m["id"]))]


def count(data: dict, key: str) -> int:
    """A TMDB count (total_pages, total_results): a non-negative integer, else 502."""
    value = data.get(key)
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    raise TmdbBadResponse()


def list_page(data: dict) -> dict:
    """Shape check for a TMDB list page, run before caching (a malformed page is not cached)."""
    results(data)
    count(data, "total_pages")
    return data


def get_list(path: str, params: dict, page: int) -> dict:
    return tmdb.get(path, {**params, "page": page}, TTL_LIST, check=list_page)


def _fetch_pages(path: str, params: dict, numbers: Iterable[int]) -> list[dict | TmdbError]:
    """Several list pages in parallel (bounded pool); a failed page is its TmdbError."""
    return list(_pool.map(lambda n: _safe(get_list, path, params, n), numbers))


def upstream_page(
    path: str, params: dict, page: int, page_size: int, keep: Callable[[dict], bool] | None = None
) -> tuple[list[dict], dict]:
    """A Foglio page of a TMDB list, deduplicated across TMDB pages.

    Adult titles and repeated ids are dropped over TMDB pages 1..n before slicing, so a movie
    never appears on two Foglio pages and every page size reads the same sequence (home row
    = head of "more"). has_next only when a next unique title was actually read. Bounded
    to LIST_MAX_PAGES upstream pages; past that, truncated. keep (quality filter) drops more
    titles before slicing, like adult ones.
    total: TMDB's count while nothing was dropped, the exact count once every page was read,
    otherwise null (unknown). Returns (movies, page fields without items).
    """
    start = (page - 1) * page_size
    end = start + page_size
    first = get_list(path, params, 1)
    total_pages, total_results = count(first, "total_pages"), count(first, "total_results")
    limit = min(total_pages, LIST_MAX_PAGES)
    n = max(1, min(math.ceil((end + 1) / TMDB_PAGE_SIZE), limit))  # +1: is there a next title?
    pages = [first, *_fetch_pages(path, params, range(2, n + 1))]
    for data in pages:
        if isinstance(data, TmdbError):
            raise data
    raw = [r for data in pages for r in results(data)]

    def usable() -> list[dict]:
        movies = unique_movies(parse_movie(r) for r in raw)
        return movies if keep is None else [m for m in movies if keep(m)]

    movies = usable()
    while len(movies) <= end and n < limit:  # drops shortened the prefix: read one more page
        n += 1
        raw += results(get_list(path, params, n))
        movies = usable()
    # With keep, unread TMDB pages may hold failing titles too: TMDB's count is never used.
    dropped = keep is not None or len(raw) != len(movies)
    truncated = total_pages > LIST_MAX_PAGES
    if truncated or (dropped and n < total_pages):
        total = None
    else:
        total = len(movies) if dropped else total_results
    return movies[start:end], {
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": None if total is None else math.ceil(total / page_size),
        "has_next": len(movies) > end,  # a next unique title was actually seen (within limit)
        "truncated": truncated,
    }


# --- search (GET /api/movies) ---------------------------------------------------------------

DISCOVER_SORT = {
    "popular": "popularity.desc",
    "rating": "vote_average.desc",
    "release_desc": "primary_release_date.desc",
    "release_asc": "primary_release_date.asc",
}
_pool = ThreadPoolExecutor(max_workers=settings.tmdb_max_concurrency, thread_name_prefix="tmdb")


def invalid_query(field: str, message: str) -> ApiError:
    return ApiError(400, "INVALID_QUERY", "검색 조건을 확인해 주세요.", {field: message})


def parse_csv_ints(value: str | None, field: str, limit: int) -> list[int]:
    if not value:
        return []
    parts = value.split(",")
    if len(parts) > limit or not all(p.strip().isdigit() for p in parts):
        raise ApiError(422, "VALIDATION_ERROR", "입력값을 확인해 주세요.", {field: "형식 오류"})
    ids = [int(p) for p in parts]
    if len(set(ids)) != len(ids):
        raise ApiError(422, "VALIDATION_ERROR", "입력값을 확인해 주세요.", {field: "중복 항목"})
    return ids


def parse_csv_codes(value: str | None, field: str) -> list[str]:
    if not value:
        return []
    codes = [c.strip() for c in value.split(",")]
    if len(codes) > 8 or len(set(codes)) != len(codes) or not all(codes):
        raise ApiError(422, "VALIDATION_ERROR", "입력값을 확인해 주세요.", {field: "형식 오류"})
    return codes


def flatrate_ids(db: Session, user: User, scope: str, codes: list[str]) -> list[int] | None:
    """TMDB provider ids for the OTT filter; None = no OTT filter, [] = nothing can match."""
    if scope == "all":
        if not codes:
            return None
        rows = list(
            db.scalars(
                select(Provider).where(Provider.code.in_(codes), Provider.available_for_filter == 1)
            )
        )
        if {p.code for p in rows} != set(codes):
            raise invalid_query("provider_codes", "필터할 수 없는 OTT입니다.")
        return sorted({pid for p in rows for pid in json.loads(p.tmdb_provider_ids_json)})
    subscribed = set(
        db.scalars(select(UserProvider.provider_code).where(UserProvider.user_id == user.id))
    )
    if not set(codes) <= subscribed:
        raise invalid_query("provider_codes", "구독 중인 OTT만 선택할 수 있습니다.")
    wanted = codes or subscribed
    rows = db.scalars(
        select(Provider).where(Provider.code.in_(wanted), Provider.available_for_filter == 1)
    )
    return sorted({pid for p in rows for pid in json.loads(p.tmdb_provider_ids_json)})


def offer_list(kr: dict, kind: str) -> list:
    """One offer type of a KR entry: missing = none; present but not an array = 502."""
    value = kr.get(kind)
    if value is None:
        return []
    if not isinstance(value, list):
        raise TmdbBadResponse()
    return value


def kr_entry(data: dict) -> dict:
    """KR entry of a watch/providers body. No KR entry = {} (nothing offered in Korea); a KR
    value, offer list, offer or provider_id of the wrong type is a bad response (checked
    before caching), never read as "no OTT"."""
    region = data.get("results")
    if not isinstance(region, dict):
        raise TmdbBadResponse()
    kr = region.get(REGION)
    if kr is None:
        return {}
    if not isinstance(kr, dict):
        raise TmdbBadResponse()
    for kind in PROVIDER_TYPES:
        for offer in offer_list(kr, kind):
            if not isinstance(offer, dict):
                raise TmdbBadResponse()
            positive_int(offer.get("provider_id"))  # array/object/string/bool/<=0 -> 502
    return kr


def kr_watch_providers(movie_id: int) -> dict:
    """KR entry of /movie/{id}/watch/providers (malformed bodies are not cached)."""
    return kr_entry(
        tmdb.get(f"/movie/{movie_id}/watch/providers", ttl=TTL_RELEASE_OTT, check=kr_entry)
    )


def _flatrate_match(movie_id: int, provider_ids: set[int]) -> bool:
    flatrate = offer_list(kr_watch_providers(movie_id), "flatrate")
    return any(p["provider_id"] in provider_ids for p in flatrate)  # shape checked in kr_entry


def _filtered(
    candidates: list[dict], genre_ids: list[int], provider_ids: list[int] | None
) -> tuple[list[dict], bool]:
    """Genre (OR) and per-title KR flatrate filter: (kept, some checks failed)."""
    if genre_ids:
        candidates = [m for m in candidates if set(m["genre_ids"]) & set(genre_ids)]
    if not provider_ids:
        return candidates, False
    wanted = set(provider_ids)
    checks = list(_pool.map(lambda m: _safe(_flatrate_match, m["id"], wanted), candidates))
    errors = [c for c in checks if isinstance(c, TmdbError)]
    if errors and len(errors) == len(checks):
        raise errors[0]  # nothing verified: an outage, not "no titles on your OTT"
    # some unknown: return the verified ones, flagged as partial
    return [m for m, ok in zip(candidates, checks, strict=True) if ok is True], bool(errors)


def _candidates(
    path: str,
    params: dict,
    genre_ids: list[int],
    provider_ids: list[int] | None,
    sort: str,
) -> tuple[list[dict], bool]:
    """Scan at most 5 upstream pages, filter on the server, sort (cached 5 min).

    Used for title search (TMDB search cannot filter) and for the my-OTT filter: TMDB's
    discover monetization filter is not tied to the chosen provider (a title buy-only on
    wavve still matches "wavve + flatrate"), so each title's KR flatrate is checked.
    """
    key = ("movie-candidates", path, tuple(sorted(params.items())), tuple(genre_ids),
           tuple(provider_ids or ()), sort)  # fmt: skip
    cached = cache.get(key)
    if cached is not None:
        return cached
    movies: dict[int, dict] = {}
    truncated = False
    for page in range(1, MAX_UPSTREAM_PAGES + 1):
        data = get_list(path, params, page)
        for raw in results(data):
            movie = parse_movie(raw)
            movies.setdefault(movie["id"], movie)
        if page >= count(data, "total_pages"):
            break
    else:
        truncated = True  # more upstream pages exist than we scanned
    candidates = [m for m in movies.values() if not m["adult"]]
    candidates, failed = _filtered(candidates, genre_ids, provider_ids)
    result = (sort_movies(candidates, sort), truncated or failed)
    if not failed:  # a partial result from an outage is not cached; next request retries
        cache.set(key, result, TTL_LIST)
    return result


def scan_pages(path: str, params: dict, pages: int = MAX_UPSTREAM_PAGES) -> tuple[list[dict], bool]:
    """Pages 1..n of a TMDB list in order: page 1, then the rest in parallel (bounded pool).

    Returns (unique non-adult movies, truncated). Page 1 failing fails the call. A later page
    failing keeps only the pages before it (so positions never shift) and marks the result
    truncated, as does having more pages than scanned.
    """
    first = get_list(path, params, 1)
    total_pages = count(first, "total_pages")
    last = min(total_pages, pages, TMDB_MAX_PAGE)
    read = [first]
    for data in _fetch_pages(path, params, range(2, last + 1)):
        if isinstance(data, TmdbError):
            break
        read.append(data)
    raw = [r for data in read for r in results(data)]
    return unique_movies(parse_movie(r) for r in raw), len(read) < last or total_pages > last


def verified_ott_movies(
    provider_ids: list[int], need: int, keep: Callable[[dict], bool] | None = None
) -> tuple[list[dict], dict]:
    """Home "my OTT": discover titles in TMDB popularity order, kept only when KR flatrate on
    one of provider_ids is confirmed per title (same rule as /api/movies?scope=my_ott).

    Stops once `need` titles are confirmed (one more than the requested page needs, for
    has_next) instead of checking all 5 pages: the first page costs ~1 discover page of
    checks rather than ~100. Titles failing keep (quality) are dropped before
    their OTT check. Order is TMDB's, so every page reads the same prefix.
    Returns (confirmed movies, {"complete": every upstream page read without errors,
    "truncated": scan limit hit with pages left, or some checks failed}). All checks failing
    raises.
    """
    params = {
        "language": LANGUAGE,
        "region": REGION,
        "include_adult": "false",
        "sort_by": DISCOVER_SORT["popular"],
        "with_watch_providers": "|".join(map(str, provider_ids)),
        "watch_region": REGION,
        "with_watch_monetization_types": "flatrate",
    }
    wanted = set(provider_ids)
    confirmed: list[dict] = []
    seen: set[int] = set()
    errors: list[TmdbError] = []
    checked = 0
    for page in range(1, MAX_UPSTREAM_PAGES + 1):
        data = get_list("/discover/movie", params, page)
        total_pages = count(data, "total_pages")
        batch = [
            m
            for m in unique_movies(parse_movie(r) for r in results(data))
            if m["id"] not in seen and (keep is None or keep(m))
        ]
        seen.update(m["id"] for m in batch)
        checks = list(_pool.map(lambda m: _safe(_flatrate_match, m["id"], wanted), batch))
        checked += len(checks)
        errors += [c for c in checks if isinstance(c, TmdbError)]
        confirmed += [m for m, ok in zip(batch, checks, strict=True) if ok is True]
        if page >= total_pages or len(confirmed) >= need:
            break
    if checked and len(errors) == checked:
        raise errors[0]  # nothing verified: an outage, not "no titles on your OTT"
    # Stopping early because the page is full is not truncation; reaching the 5-page scan
    # limit with upstream pages left is, even when that last page filled the request.
    capped = page == MAX_UPSTREAM_PAGES and total_pages > page
    return confirmed, {
        "complete": page >= total_pages and not errors,
        "truncated": capped or bool(errors),
    }


def _safe(fn: Callable, *args: Any) -> Any:
    try:
        return fn(*args)
    except TmdbError as exc:
        return exc


PERSON_OTT_CHECKS = 100  # same bound as a 5-page title scan


def _squash(value: str) -> str:
    return "".join(value.split()).casefold()


def person_match(q: str) -> dto.MatchedPerson | None:
    """The top TMDB person for q when its name equals q ignoring spaces and case (FGL-16-B):
    "톰크루즈" is Tom Cruise, a title like "기생충" stays a title search. Same request (and
    cache) as the internal person action."""
    params = {"query": q, "language": LANGUAGE, "include_adult": "false"}
    found = [r for r in results(get_list("/search/person", params, 1)) if r.get("id")]
    if not found:
        return None
    top = found[0]  # TMDB orders matches by popularity
    names = [n for n in (text(top.get("name")), text(top.get("original_name"))) if n]
    if not any(_squash(n) == _squash(q) for n in names):
        return None
    return dto.MatchedPerson(id=positive_int(top.get("id")), name=names[0])


def _person_movies(
    q: str, genre_ids: list[int], provider_ids: list[int] | None, sort: str
) -> tuple[dto.MatchedPerson | None, list[dict], bool]:
    """(person, their acted or directed movies filtered and sorted, partial). Any TMDB failure
    on this side means "not a person search": the title search still answers."""
    from app.services import people  # people imports this module

    try:
        person = person_match(q)
        if person is None:
            return None, [], False
        films = [f["movie"] for f in people.filmography(person.id)
                 if {"actor", "director"} & set(f["roles"])]  # fmt: skip
        capped = bool(provider_ids) and len(films) > PERSON_OTT_CHECKS
        if capped:  # each title costs a KR flatrate check
            films = sort_movies(films, "popular")[:PERSON_OTT_CHECKS]
        films, failed = _filtered(films, genre_ids, provider_ids)
    except TmdbError:
        return None, [], False
    return person, sort_movies(films, sort), capped or failed


def search(
    db: Session,
    user: User,
    *,
    q: str | None,
    genre_ids: str | None,
    scope: str,
    provider_codes: str | None,
    sort: str,
    page: int,
    page_size: int,
) -> dto.SearchPage[dto.MovieSummary]:
    q = (q or "").strip()
    genres = parse_csv_ints(genre_ids, "genre_ids", limit=19)
    if genres:
        known = set(db.scalars(select(Genre.id).where(Genre.id.in_(genres))))
        if known != set(genres):
            raise invalid_query("genre_ids", "알 수 없는 장르입니다.")
    provider_ids = flatrate_ids(db, user, scope, parse_csv_codes(provider_codes, "provider_codes"))
    if provider_ids == []:
        return dto.SearchPage(**page_of([], page, page_size, truncated=False))

    if q:
        path = "/search/movie"
        params = {"query": q, "language": LANGUAGE, "region": REGION, "include_adult": "false"}
    else:
        path = "/discover/movie"
        params = {
            "language": LANGUAGE,
            "region": REGION,
            "include_adult": "false",
            "sort_by": DISCOVER_SORT[sort],
            "with_genres": "|".join(map(str, genres)) or None,  # | = OR
        }
        if sort == "rating":
            params["vote_count.gte"] = RATING_MIN_VOTES
        if provider_ids:
            params |= {
                "with_watch_providers": "|".join(map(str, provider_ids)),
                "watch_region": REGION,
                "with_watch_monetization_types": "flatrate",
            }
    params = {k: v for k, v in params.items() if v is not None}

    if q or provider_ids:  # needs server-side filtering: bounded scan, honest totals
        candidates, truncated = _candidates(path, params, genres, provider_ids, sort)
        person = None
        if q:  # the person's movies first, then the title matches not already listed
            person, own, partial = _person_movies(q, genres, provider_ids, sort)
            ids = {m["id"] for m in own}
            candidates = own + [m for m in candidates if m["id"] not in ids]
            truncated = truncated or partial
        fields = page_of(candidates, page, page_size, truncated)
        items = summaries(db, user, fields["items"])
        return dto.SearchPage(**{**fields, "items": items}, matched_person=person)
    movies, fields = upstream_page(path, params, page, page_size)
    return dto.SearchPage(items=summaries(db, user, movies), **fields)


# --- detail ---------------------------------------------------------------------------------

PROVIDER_TYPES = ("free", "ads", "flatrate", "rent", "buy")
_YOUTUBE_KEY = re.compile(r"^[A-Za-z0-9_-]{11}$")
MAX_CAST = 10


def movie_base(movie_id: int) -> dict:
    """/movie/{id} with credits (30 min cache); adult titles are treated as not found."""
    data = tmdb.get(
        f"/movie/{movie_id}", {"language": LANGUAGE, "append_to_response": "credits"}, TTL_DETAIL
    )
    if data.get("adult") is True:
        raise TmdbNotFound()
    if positive_int(data.get("id")) != movie_id or not isinstance(data.get("credits"), dict):
        raise TmdbBadResponse()
    return data


def people_of(credits: dict) -> tuple[list[dict], list[dict]]:
    """Directors (crew job=Director, deduped) and up to 10 cast members in billing order."""
    directors: dict[int, dict] = {}
    for crew in results(credits, "crew"):
        if crew.get("job") == "Director":
            directors.setdefault(positive_int(crew.get("id")), crew)
    cast_rows = [c for c in results(credits, "cast") if isinstance(c.get("order"), int)]
    cast: dict[int, dict] = {}
    for c in sorted(cast_rows, key=lambda c: c["order"]):
        cast.setdefault(positive_int(c.get("id")), c)
    return list(directors.values()), list(cast.values())[:MAX_CAST]


def person_summary(raw: dict, bases: dict[str, str], roles: list[str]) -> dto.PersonSummary:
    name = text(raw.get("name")) or text(raw.get("original_name")) or ""
    return dto.PersonSummary(
        id=positive_int(raw.get("id")),
        name=name,
        original_name=text(raw.get("original_name")),
        profile_url=image_url(bases, "profile", raw.get("profile_path")),
        roles=roles,
    )


def kr_release(movie_id: int, ttl: int = TTL_RELEASE_OTT) -> tuple[str | None, str | None]:
    """(KR theatrical date, KR certification). type 3 = theatrical; type 2 (limited) is only
    a candidate for the certification. Ambiguous values stay null (never invented).
    ttl=0 bypasses the cache (release notification batch, 03 §11)."""
    data = tmdb.get(f"/movie/{movie_id}/release_dates", ttl=ttl)
    entries = [
        rd
        for country in results(data)
        if country.get("iso_3166_1") == REGION
        for rd in results(country, "release_dates")
    ]
    theatrical = sorted(
        e["release_date"][:10]
        for e in entries
        if e.get("type") == 3
        and isinstance(e.get("release_date"), str)
        and _DATE.match(e["release_date"][:10])
    )
    certs = {
        t: {text(e.get("certification")) for e in entries if e.get("type") == t} - {None}
        for t in (3, 2)
    }
    other = {text(e.get("certification")) for e in entries} - {None}
    cert_pool = certs[3] or certs[2] or other
    return (theatrical[0] if theatrical else None, cert_pool.pop() if len(cert_pool) == 1 else None)


HIDDEN_PROVIDER_IDS = {1796}  # Netflix Standard with Ads: separate product, never shown


def merge_providers(kr: dict) -> list[dict]:
    """All KR offer types, one entry per provider id, ordered by TMDB display priority."""
    merged: dict[int, dict] = {}
    for kind in PROVIDER_TYPES:
        for offer in offer_list(kr, kind):
            if not isinstance(offer, dict):
                continue
            pid = positive_int(offer.get("provider_id"))
            if pid in HIDDEN_PROVIDER_IDS:
                continue
            entry = merged.setdefault(
                pid,
                {
                    "provider_id": pid,
                    "name": text(offer.get("provider_name")) or "",
                    "logo_path": offer.get("logo_path"),
                    "priority": offer.get("display_priority")
                    if isinstance(offer.get("display_priority"), int)
                    else 10**6,
                    "types": [],
                },
            )
            if kind not in entry["types"]:
                entry["types"].append(kind)
    return sorted(merged.values(), key=lambda e: (e["priority"], e["provider_id"]))


def pick_trailer(movie_id: int) -> dict | None:
    """YouTube Trailer: official first, then Korean before English; key format checked."""
    data = tmdb.get(
        f"/movie/{movie_id}/videos",
        {"language": LANGUAGE, "include_video_language": "ko,en"},
        TTL_DETAIL,
    )
    candidates = [
        v
        for v in results(data)
        if v.get("site") == "YouTube"
        and v.get("type") == "Trailer"
        and v.get("iso_639_1") in ("ko", "en")
        and isinstance(v.get("key"), str)
        and _YOUTUBE_KEY.match(v["key"])
    ]
    if not candidates:
        return None
    best = min(candidates, key=lambda v: (v.get("official") is not True, v["iso_639_1"] != "ko"))
    return {
        "site": "YouTube",
        "key": best["key"],
        "language": best["iso_639_1"],
        "official": best.get("official") is True,
    }


def provider_codes_by_id(db: Session) -> dict[int, str]:
    """Verified TMDB provider id -> Foglio code (only mappings enabled for filtering)."""
    rows = db.scalars(select(Provider).where(Provider.available_for_filter == 1))
    return {pid: p.code for p in rows for pid in json.loads(p.tmdb_provider_ids_json)}


def subscribed_codes(db: Session, user: User) -> set[str]:
    return set(
        db.scalars(select(UserProvider.provider_code).where(UserProvider.user_id == user.id))
    )


def availability(
    offers: dict | TmdbError, codes: dict[int, str], subscribed: set[str], bases: dict[str, str]
) -> tuple[list[dto.ProviderAvailability], str]:
    """KR offers (or the error fetching them) -> (ProviderAvailability list, metadata status)."""
    merged = offers if isinstance(offers, TmdbError) else _safe(merge_providers, offers)
    if isinstance(merged, TmdbError):
        return [], "unavailable"
    providers = [
        dto.ProviderAvailability(
            provider_id=p["provider_id"],
            code=codes.get(p["provider_id"]),
            name=p["name"],
            logo_url=image_url(bases, "logo", p["logo_path"]),
            types=p["types"],
            subscribed="flatrate" in p["types"] and codes.get(p["provider_id"]) in subscribed,
        )
        for p in merged
    ]
    return providers, "available" if providers else "empty"


def detail(db: Session, user: User, movie_id: int) -> dto.MovieDetail:
    base = movie_base(movie_id)  # failures here fail the whole request (404/502/503)
    movie = parse_movie(base)
    directors, cast = people_of(base["credits"])

    # Extras fail independently: status "unavailable" instead of failing the page.
    release, offers, trailer = _pool.map(
        lambda fn: _safe(fn, movie_id), (kr_release, kr_watch_providers, pick_trailer)
    )
    bases = image_bases()
    mine = personal_fields(db, user.id, [movie_id])
    providers, providers_status = availability(
        offers, provider_codes_by_id(db), subscribed_codes(db, user), bases
    )

    kr_date = certification = None
    release_status = "unavailable"
    if not isinstance(release, TmdbError):
        kr_date, certification = release
        release_status = "available" if kr_date or certification else "empty"

    trailer_status = (
        "unavailable" if isinstance(trailer, TmdbError) else "available" if trailer else "empty"
    )
    genres = [
        dto.Genre(id=g["id"], name=text(g.get("name")) or "")
        for g in base.get("genres") or []
        if isinstance(g, dict) and isinstance(g.get("id"), int)
    ]
    runtime = base.get("runtime")
    return dto.MovieDetail(
        **summary(movie, bases, mine).model_dump(),
        overview=text(base.get("overview")) or "",
        runtime_minutes=runtime if isinstance(runtime, int) and runtime > 0 else None,
        genres=genres,
        kr_release_date=kr_date,
        certification=certification,
        directors=[person_summary(d, bases, ["director"]) for d in directors],
        cast=[person_summary(c, bases, ["actor"]) for c in cast],
        providers=providers,
        providers_status=providers_status,
        trailer=None if isinstance(trailer, TmdbError) else trailer,
        trailer_status=trailer_status,
        release_status=release_status,
    )


def similar(
    db: Session, user: User, movie_id: int, page: int, page_size: int
) -> dto.Page[dto.MovieSummary]:
    from app.services.quality import recommendable  # quality imports this module

    movies, fields = upstream_page(
        f"/movie/{movie_id}/similar",
        {"language": LANGUAGE},
        page,
        page_size,
        keep=lambda m: m["id"] != movie_id and recommendable(m),
    )
    return dto.Page(items=summaries(db, user, movies), **fields)
