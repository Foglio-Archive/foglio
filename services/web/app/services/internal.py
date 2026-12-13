"""Read-only data for Kino (FGL-09): the same TMDB client, cache, checks and OTT rules as the
public API. Only the user resolved from the forwarded session cookie is ever read."""

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients.tmdb import LANGUAGE, REGION, TmdbError
from app.models import Genre, Provider, User, UserMovieRecord
from app.schemas import internal as dto
from app.services import home, movies, people
from app.services.artists import list_artists
from app.services.quality import recommendable
from app.services.report import taste_context
from app.services.settings import read_settings

SUMMARY_FIELDS = set(dto.MovieSummary.model_fields)
HIGH_RATING_HALF = 8  # personal rating 4.0+ (rating_half stores rating x 2)


def _candidates(db: Session, user: User, action: str, data: dict, page: int) -> dto.MovieList:
    found = movies.unique_movies(movies.parse_movie(r) for r in movies.results(data))
    pages = min(movies.count(data, "total_pages"), 5)  # tools read at most 5 pages
    summaries = movies.summaries(db, user, found)
    return dto.MovieList(
        action=action,
        items=[
            dto.CandidateMovie(movie=s, overview=m["overview"], recommendable=recommendable(m))
            for m, s in zip(found, summaries, strict=True)
        ],
        page=page,
        has_next=page < pages,
    )


def search(db: Session, user: User, q: dto.SearchQuery) -> dto.MovieList:
    params = {"query": q.q, "language": LANGUAGE, "region": REGION, "include_adult": "false"}
    return _candidates(db, user, "search", movies.get_list("/search/movie", params, q.page), q.page)


def discover(db: Session, user: User, q: dto.DiscoverQuery) -> dto.MovieList:
    """Like GET /api/movies without the my_ott subscription limit: Kino also looks for titles
    on OTTs the user does not subscribe to (other_ott). Every OTT claim is still checked per
    title with action=providers before a card is shown."""
    genres = sorted(set(q.genre_ids))
    if genres and set(db.scalars(select(Genre.id).where(Genre.id.in_(genres)))) != set(genres):
        raise movies.invalid_query("genre_ids", "알 수 없는 장르입니다.")
    params = {
        "language": LANGUAGE,
        "region": REGION,
        "include_adult": "false",
        "sort_by": movies.DISCOVER_SORT[q.sort],
    }
    if genres:
        params["with_genres"] = "|".join(map(str, genres))  # OR, as the public API
    if q.sort == "rating":
        params["vote_count.gte"] = movies.RATING_MIN_VOTES
    if q.provider_codes:
        rows = list(
            db.scalars(
                select(Provider).where(
                    Provider.code.in_(q.provider_codes), Provider.available_for_filter == 1
                )
            )
        )
        if {p.code for p in rows} != set(q.provider_codes):
            raise movies.invalid_query("provider_codes", "필터할 수 없는 OTT입니다.")
        ids = sorted({pid for p in rows for pid in json.loads(p.tmdb_provider_ids_json)})
        params |= {
            "with_watch_providers": "|".join(map(str, ids)),
            "watch_region": REGION,
            "with_watch_monetization_types": "flatrate",
        }
    data = movies.get_list("/discover/movie", params, q.page)
    return _candidates(db, user, "discover", data, q.page)


PERSON_PAGE = 20


def person(db: Session, user: User, q: dto.PersonQuery) -> dto.PersonMovies:
    """Movies of the best TMDB match for a name (FGL-16-B): the same cached filmography as the
    public person page, filtered by role, sorted, 20 per page."""
    params = {"query": q.name, "language": LANGUAGE, "include_adult": "false"}
    found = [r for r in movies.results(movies.get_list("/search/person", params, 1)) if r.get("id")]
    if not found:
        return dto.PersonMovies(person=None, items=[], page=q.page, has_next=False)
    raw = found[0]  # TMDB orders matches by popularity
    pid = movies.positive_int(raw.get("id"))
    roles = {"any": {"actor", "director"}, "actor": {"actor"}, "director": {"director"}}[q.role]
    films = [f["movie"] for f in people.filmography(pid) if roles & set(f["roles"])]
    ordered = movies.sort_movies(films, q.sort)
    start = (q.page - 1) * PERSON_PAGE
    chunk = ordered[start : start + PERSON_PAGE]
    summaries = movies.summaries(db, user, chunk)
    return dto.PersonMovies(
        person=dto.PersonRef(
            id=pid,
            name=movies.text(raw.get("name")) or q.name,
            known_for_department=movies.text(raw.get("known_for_department")),
        ),
        items=[
            dto.CandidateMovie(movie=s, overview=m["overview"], recommendable=recommendable(m))
            for m, s in zip(chunk, summaries, strict=True)
        ],
        page=q.page,
        has_next=start + PERSON_PAGE < len(ordered),
    )


def detail(db: Session, user: User, movie_id: int) -> dto.MovieFacts:
    facts = movies.detail(db, user, movie_id)  # 404 / 502 / 503 as the public detail
    quality = recommendable(movies.parse_movie(movies.movie_base(movie_id)))  # cached body
    return dto.MovieFacts(movie=facts, recommendable=quality)


def providers(db: Session, user: User, movie_id: int) -> dto.MovieProviders:
    """KR offers; a TMDB failure is status "unavailable", never an empty "no OTT" answer.

    Mapped offers carry the catalog name (넷플릭스, 디즈니+ ...) that the rest of Foglio shows
    instead of TMDB's provider_name; unmapped offers keep TMDB's name (FGL-09-B-R2)."""
    offers = movies._safe(movies.kr_watch_providers, movie_id)
    found, status = movies.availability(
        offers,
        movies.provider_codes_by_id(db),
        movies.subscribed_codes(db, user),
        movies.image_bases(),
    )
    names = {p.code: p.name for p in db.scalars(select(Provider))}
    found = [p.model_copy(update={"name": names[p.code]}) if p.code in names else p for p in found]
    return dto.MovieProviders(movie_id=movie_id, providers=found, providers_status=status)


def upcoming(db: Session, user: User) -> dto.Upcoming:
    page = home.section(db, user, "upcoming", page=1, page_size=10, period=None,
                        provider_codes=None, genre_id=None, theme_id=None)  # fmt: skip
    items = [
        dto.UpcomingMovie(
            movie=dto.MovieSummary.model_validate(i.model_dump(include=SUMMARY_FIELDS)),
            kr_release_date=i.kr_release_date,
        )
        for i in page.items
    ]
    return dto.Upcoming(items=items, truncated=page.truncated)


def context(db: Session, user: User, year: int | None) -> dto.ReportContext:
    data, revision = taste_context(db, user.id, year)
    rows = db.execute(
        select(UserMovieRecord.movie_id, UserMovieRecord.rating_half).where(
            UserMovieRecord.user_id == user.id, UserMovieRecord.status == "watched"
        )
    ).all()
    prefs = read_settings(db, user)
    try:  # Kino "좋아하는 감독/배우" questions; a TMDB outage only hides them
        favorites = [
            {"name": a.person.name, "roles": a.person.roles}
            for a in list_artists(db, user, role="all", sort="recent", page=1, page_size=20).items
        ]
    except TmdbError:
        favorites = []
    return dto.ReportContext(
        revision=revision,
        preferences=dto.Preferences(genre_ids=prefs.genre_ids, provider_codes=prefs.provider_codes),
        watched_movie_ids=sorted(m for m, _ in rows),
        high_rated_movie_ids=sorted(m for m, half in rows if (half or 0) >= HIGH_RATING_HALF),
        report=data,
        favorite_artists=favorites,
    )
