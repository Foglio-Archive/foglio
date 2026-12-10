"""Home sections (03 §4.1, WF-04/04A-G). The home row and its "more" page call the same
section with the same query, so both read one list in one order.

Only user-free TMDB data is cached (through the TMDB client); per-user filters and fields
(watched, subscriptions, favorites, ratings) are read from SQLite on every request.
"""

from itertools import zip_longest

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients.tmdb import LANGUAGE, REGION, TTL_LIST, TmdbError, TmdbNotFound, tmdb
from app.core import clock
from app.models import FavoriteArtist, Genre, Movie, Person, User, UserGenre, UserMovieRecord
from app.schemas import home as dto
from app.services.movies import (
    MAX_UPSTREAM_PAGES,
    _pool,
    _safe,
    count,
    flatrate_ids,
    get_list,
    image_bases,
    image_url,
    invalid_query,
    kr_release,
    page_of,
    parse_csv_codes,
    parse_movie,
    personal_fields,
    results,
    scan_pages,
    sort_movies,
    summary,
    unique_movies,
    upstream_page,
    verified_ott_movies,
)
from app.services.people import filmography
from app.services.quality import RECOMMENDATION_MIN_VOTES, recommendable

# Query parameters each section accepts; any other one is a 400 (never silently ignored).
SECTION_PARAMS = {
    "trending": {"period"},
    "my_ott": {"provider_codes"},
    "genres": {"genre_id"},
    "curation": {"theme_id"},
}
REQUIRED_PARAM = {"genres": "genre_id", "curation": "theme_id"}

TRENDING_SIZE = 10  # 03 §4.1: top 10, fixed
TRENDING_MAX_PAGES = 5  # TMDB pages read to find 10 recommendable titles (~100 candidates)
TASTE_MIN_RATING_HALF = 8  # personal rating >= 4.0 seeds recommendations (proposal, §4 evidence)
TASTE_MAX_SEEDS = 3  # recommendations pages; discover fills the rest of the 5-page budget
ARTISTS_MAX = 20  # favorites read per request (most recently added first)
ARTIST_ROLES = ("director", "actor")  # 03 §4.1: directed or acted in

# Server-fixed curation rules (WF-04G). Only TMDB genre / keyword ids and TMDB vote figures:
# the reason states the rule itself, not a claim about the film. Keyword ids checked against
# live TMDB (/keyword/{id}) on 2026-12-10.
CURATION = {
    "lingering": (
        {"with_genres": "18", "vote_average.gte": 7.5, "vote_count.gte": 1000},
        "드라마 · TMDB 평점 7.5/10 이상 · 투표 1,000건 이상",
    ),
    "space": (
        {"with_keywords": "9882|3801|14626", "vote_count.gte": 200},  # space|space travel|astronaut
        "TMDB 키워드 space · space travel · astronaut",
    ),
    "visual": (
        {"with_genres": "14|16|12", "vote_average.gte": 7.5, "vote_count.gte": 1000},
        "판타지 · 애니메이션 · 모험 · TMDB 평점 7.5/10 이상 · 투표 1,000건 이상",
    ),
}

BASE_PARAMS = {"language": LANGUAGE, "region": REGION}
DISCOVER_PARAMS = {**BASE_PARAMS, "include_adult": "false", "sort_by": "popularity.desc"}
# Asked of TMDB too (discover only), so scanned pages are not spent on titles under the floor.
MIN_VOTES = {"vote_count.gte": RECOMMENDATION_MIN_VOTES}


def section(
    db: Session,
    user: User,
    name: str,
    *,
    page: int,
    page_size: int,
    period: str | None,
    provider_codes: str | None,
    genre_id: int | None,
    theme_id: str | None,
) -> dto.SectionPage:
    given = {
        "period": period,
        "provider_codes": provider_codes,
        "genre_id": genre_id,
        "theme_id": theme_id,
    }
    for field, value in given.items():
        if value is not None and field not in SECTION_PARAMS.get(name, ()):
            raise invalid_query(field, f"{name} 섹션에서는 사용할 수 없습니다.")
    required = REQUIRED_PARAM.get(name)
    if required and given[required] is None:
        raise invalid_query(required, f"{name} 섹션에 필요합니다.")

    out = Page(db, user, name, page, page_size)
    # Every movie list except artists keeps only recommendable() titles (FGL-06-B-R3/R4);
    # artists (favorite people's credits), search and personal records are not filtered.
    if name == "popular":
        return out.upstream("/movie/popular", BASE_PARAMS, keep=recommendable)
    if name == "now_playing":
        return out.upstream("/movie/now_playing", BASE_PARAMS, keep=recommendable)
    if name == "genres":
        if db.get(Genre, genre_id) is None:
            raise invalid_query("genre_id", "알 수 없는 장르입니다.")
        params = {**DISCOVER_PARAMS, "with_genres": str(genre_id), **MIN_VOTES}
        return out.upstream("/discover/movie", params, keep=recommendable)
    if name == "curation":
        rule, reason = CURATION[theme_id]
        return out.upstream(
            "/discover/movie", {**DISCOVER_PARAMS, **rule}, reason=reason, keep=recommendable
        )
    if name == "trending":
        return trending(out, period or "day")
    if name == "my_ott":
        return my_ott(out, provider_codes)
    if name == "upcoming":
        return upcoming(out)
    if name == "classics":
        return classics(out)
    if name == "taste":
        return taste(out)
    return artists(out)


class Page:
    """Builds a SectionPage for one request: personal fields for this user only."""

    def __init__(self, db: Session, user: User, name: str, page: int, page_size: int) -> None:
        self.db, self.user, self.name, self.page, self.page_size = db, user, name, page, page_size

    def upstream(
        self, path: str, params: dict, reason: str | None = None, keep=None
    ) -> dto.SectionPage:
        """TMDB-paginated list (totals from TMDB, capped at its 500-page limit)."""
        movies, fields = upstream_page(path, params, self.page, self.page_size, keep)
        return self.build([{"movie": m, "reason": reason} for m in movies], fields)

    def listed(self, entries: list[dict], truncated: bool) -> dto.SectionPage:
        """A fully built candidate list paginated here."""
        fields = page_of(entries, self.page, self.page_size, truncated)
        return self.build(fields.pop("items"), fields)

    def blank(self, state: str) -> dto.SectionPage:
        fields = page_of([], self.page, self.page_size, truncated=False)
        return self.build(fields.pop("items"), fields, state)

    def watched_ids(self) -> set[int]:
        return set(
            self.db.scalars(
                select(UserMovieRecord.movie_id).where(
                    UserMovieRecord.user_id == self.user.id, UserMovieRecord.status == "watched"
                )
            )
        )

    def build(self, entries: list[dict], fields: dict, state: str | None = None) -> dto.SectionPage:
        fields = {k: v for k, v in fields.items() if k != "items"}
        bases = image_bases()
        mine = personal_fields(self.db, self.user.id, (e["movie"]["id"] for e in entries))
        items = [
            dto.SectionItem(
                **summary(e["movie"], bases, mine).model_dump(),
                rank=e.get("rank"),
                reason=e.get("reason"),
                kr_release_date=e.get("kr_release_date"),
                related_artists=e.get("related_artists"),
            )
            for e in entries
        ]
        if state is None:
            state = "empty" if fields["total"] == 0 or (self.page == 1 and not items) else "normal"
        return dto.SectionPage(section=self.name, state=state, items=items, **fields)


def first_error_if_all_failed(outcomes: list) -> None:
    errors = [o for o in outcomes if isinstance(o, TmdbError)]
    if outcomes and len(errors) == len(outcomes):
        raise errors[0]  # every lookup failed: an outage, not an empty result


# --- sections -------------------------------------------------------------------------------


def trending(out: Page, period: str) -> dto.SectionPage:
    """First 10 recommendable titles in TMDB's trending order; rank = position after the
    filter (1..10, no gaps), the same on every page.

    TMDB pages are read one at a time until 10 titles pass, at most TRENDING_MAX_PAGES.
    A failing page fails the call while no title has passed yet (an outage, not "nothing
    trending"); once some have, a later failure keeps them (truncated).
    """
    path = f"/trending/movie/{period}"  # day and week are separate cache entries
    raw: list[dict] = []
    top: list[dict] = []
    read, total_pages, failed = 0, 1, False
    while len(top) < TRENDING_SIZE and read < min(total_pages, TRENDING_MAX_PAGES):
        try:
            data = get_list(path, {"language": LANGUAGE}, read + 1)
        except TmdbError:
            if not top:
                raise
            failed = True
            break
        read += 1
        total_pages = count(data, "total_pages")
        raw += results(data)
        top = [m for m in unique_movies(parse_movie(r) for r in raw) if recommendable(m)]
    top = top[:TRENDING_SIZE]
    truncated = len(top) < TRENDING_SIZE and (failed or read < total_pages)  # unread pages left
    return out.listed([{"movie": m, "rank": i} for i, m in enumerate(top, 1)], truncated)


def my_ott(out: Page, provider_codes: str | None) -> dto.SectionPage:
    codes = parse_csv_codes(provider_codes, "provider_codes")
    provider_ids = flatrate_ids(out.db, out.user, "my_ott", codes)  # 400 if not subscribed
    if not provider_ids:
        return out.blank("no_subscriptions")  # no subscription, or none with a verified id
    need = out.page * out.page_size + 1
    movies, status = verified_ott_movies(provider_ids, need, keep=recommendable)
    fields = page_of(movies, out.page, out.page_size, status["truncated"])
    if not status["complete"]:  # stopped early or scan limited: total unknown
        fields |= {"total": None, "total_pages": None}
    return out.build([{"movie": m} for m in fields.pop("items")], fields)


def upcoming(out: Page) -> dto.SectionPage:
    """KR theatrical (type 3) date from /release_dates, today (KST) or later; date order.
    Only recommendable() titles are looked up, without the vote floor (unreleased films
    have few votes); 5 TMDB pages, as before.

    No KR theatrical date -> left out (foreign dates are never used). A failed lookup -> left
    out and the result marked truncated (unknown, not "no date"); all failing -> 502/503.
    """
    today = clock.kst_today()
    movies, truncated = scan_pages("/movie/upcoming", BASE_PARAMS)
    movies = [m for m in movies if recommendable(m, min_votes=0)]  # before the date lookup
    releases = list(_pool.map(lambda m: _safe(kr_release, m["id"]), movies))
    first_error_if_all_failed(releases)
    entries = [
        {"movie": m, "kr_release_date": r[0]}
        for m, r in zip(movies, releases, strict=True)
        if not isinstance(r, TmdbError) and r[0] and r[0] >= today
    ]
    entries.sort(key=lambda e: (e["kr_release_date"], e["movie"]["id"]))
    failed = any(isinstance(r, TmdbError) for r in releases)
    return out.listed(entries, truncated or failed)


def classics(out: Page) -> dto.SectionPage:
    """/movie/top_rated (5 pages) minus this user's watched titles, by TMDB rating only."""
    movies, truncated = scan_pages("/movie/top_rated", BASE_PARAMS)
    watched = out.watched_ids()
    ranked = sorted(
        (m for m in movies if m["id"] not in watched and recommendable(m)),
        key=lambda m: (-m["vote_average"], -m["vote_count"], m["id"]),
    )
    return out.listed([{"movie": m} for m in ranked], truncated)


def taste(out: Page) -> dto.SectionPage:
    """Recommendations from highly rated watched titles + discover by preferred genres.

    Sources are interleaved (one from each in turn) in their TMDB order, deduplicated by
    movie id (first source's reason kept); watched titles are removed.
    """
    db, user = out.db, out.user
    genre_names = dict(
        db.execute(
            select(Genre.id, Genre.name_ko)
            .join(UserGenre, UserGenre.genre_id == Genre.id)
            .where(UserGenre.user_id == user.id)
            .order_by(Genre.id)
        ).all()
    )
    seeds = db.execute(
        select(Movie.id, Movie.title)
        .join(UserMovieRecord, UserMovieRecord.movie_id == Movie.id)
        .where(
            UserMovieRecord.user_id == user.id,
            UserMovieRecord.status == "watched",
            UserMovieRecord.rating_half >= TASTE_MIN_RATING_HALF,
        )
        .order_by(UserMovieRecord.rating_half.desc(), UserMovieRecord.watched_at.desc(), Movie.id)
        .limit(TASTE_MAX_SEEDS)
    ).all()
    if not genre_names and not seeds:
        return out.blank("no_preferences")

    def recommendations(movie_id: int) -> tuple[list[dict], bool]:
        try:
            data = tmdb.get(f"/movie/{movie_id}/recommendations", {"language": LANGUAGE}, TTL_LIST)
        except TmdbNotFound:
            return [], False  # seed no longer on TMDB: no recommendations, not an outage
        pages = data.get("total_pages")
        return unique_movies(parse_movie(r) for r in results(data)), isinstance(pages, int) and (
            pages > 1
        )

    outcomes = list(_pool.map(lambda s: _safe(recommendations, s.id), seeds))
    sources = [
        (o, f"높게 평가한 영화: {seed.title}") for seed, o in zip(seeds, outcomes, strict=True)
    ]
    if genre_names:
        params = {
            **DISCOVER_PARAMS,
            "with_genres": "|".join(map(str, genre_names)),  # | = OR
            **MIN_VOTES,  # was RATING_MIN_VOTES (20); the recommendation floor is stricter
        }
        found = _safe(scan_pages, "/discover/movie", params, MAX_UPSTREAM_PAGES - len(seeds))
        outcomes.append(found)
        sources.append((found, None))
    first_error_if_all_failed(outcomes)

    truncated = any(isinstance(o, TmdbError) or o[1] for o in outcomes)
    lists = [
        [(m, reason or genre_reason(m, genre_names)) for m in o[0] if recommendable(m)]
        for o, reason in sources
        if not isinstance(o, TmdbError)
    ]
    watched = out.watched_ids()
    entries: dict[int, dict] = {}
    for row in zip_longest(*lists):
        for pair in row:
            if pair and pair[0]["id"] not in watched:
                entries.setdefault(pair[0]["id"], {"movie": pair[0], "reason": pair[1]})
    return out.listed(list(entries.values()), truncated)


def genre_reason(movie: dict, genre_names: dict[int, str]) -> str:
    matched = [genre_names[g] for g in movie["genre_ids"] if g in genre_names]
    return "선호 장르: " + ", ".join(matched) if matched else "선호 장르 기반"


def artists(out: Page) -> dto.SectionPage:
    """Movies of this user's favorite people (directed or acted in), one entry per movie
    with every related favorite; popularity order (ties by movie id)."""
    favorites = out.db.execute(
        select(Person.id, Person.name, Person.original_name, Person.profile_path)
        .join(FavoriteArtist, FavoriteArtist.person_id == Person.id)
        .where(FavoriteArtist.user_id == out.user.id)
        .order_by(FavoriteArtist.added_at.desc(), Person.id)
    ).all()
    if not favorites:
        return out.blank("no_preferences")
    used = favorites[:ARTISTS_MAX]
    films = list(_pool.map(lambda p: _safe(filmography, p.id), used))
    first_error_if_all_failed(films)

    bases = image_bases()
    by_movie: dict[int, dict] = {}
    for person, credits in zip(used, films, strict=True):
        if isinstance(credits, TmdbError):
            continue
        for credit in credits:
            roles = [r for r in ARTIST_ROLES if r in credit["roles"]]
            if not roles:
                continue
            entry = by_movie.setdefault(
                credit["movie"]["id"], {"movie": credit["movie"], "related_artists": []}
            )
            entry["related_artists"].append(
                dto.PersonSummary(
                    id=person.id,
                    name=person.name,
                    original_name=person.original_name,
                    profile_url=image_url(bases, "profile", person.profile_path),
                    roles=roles,
                )
            )
    ordered = sort_movies([e["movie"] for e in by_movie.values()], "popular")
    truncated = len(favorites) > ARTISTS_MAX or any(isinstance(f, TmdbError) for f in films)
    return out.listed([by_movie[m["id"]] for m in ordered], truncated)
