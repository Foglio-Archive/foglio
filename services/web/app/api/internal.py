"""Internal API for AI and Game (03 §11.1). Mounted at /internal, outside /api: the ALB and the
Next.js rewrites only forward public /api paths, and every call needs a service token.

The caller is identified by its own header and secret; each caller may use only its routes.
The user is always the one of the forwarded foglio_session cookie, never a body field."""

import hmac
from typing import Annotated, Literal

from fastapi import APIRouter, Body, Depends, Query, Request
from sqlalchemy import select

from app.core.config import settings
from app.core.errors import ApiError
from app.models import Genre
from app.schemas import internal as dto
from app.services import internal
from app.services.auth import DbSession, OnboardedUser, _active_session
from app.services.movies import invalid_query
from app.services.quiz_facts import quiz_facts as build_quiz_facts

# caller -> (header, settings field holding its secret)
CALLERS = {
    "ai": ("x-foglio-ai-token", "ai_web_internal_token"),
    "game": ("x-foglio-game-token", "game_web_internal_token"),
}
_FORBIDDEN = (403, "INTERNAL_FORBIDDEN", "허용되지 않은 내부 요청입니다.")


def caller(request: Request) -> str | None:
    for name, (header, field) in CALLERS.items():
        sent = request.headers.get(header, "")
        expected = getattr(settings, field).get_secret_value()
        if sent and expected and hmac.compare_digest(sent.encode(), expected.encode()):
            return name
    return None


def allow(*names: str):
    """Service check, run before any user/session lookup (a 401 means the user, never the
    service). A wrong or missing token and a caller outside the route's list are both 403."""

    def check(request: Request) -> None:
        if caller(request) not in names:
            raise ApiError(*_FORBIDDEN)

    return [Depends(check)]


router = APIRouter(prefix="/internal", tags=["internal"], include_in_schema=False)


@router.post("/auth/validate", dependencies=allow("ai", "game"))
def validate(request: Request, db: DbSession) -> dto.ValidatedUser:
    found = _active_session(db, request)
    if not found:
        raise ApiError(401, "AUTH_REQUIRED", "로그인이 필요합니다.")
    user = found[1]
    return dto.ValidatedUser(user_id=user.id, onboarding_completed=bool(user.onboarding_completed))


@router.post("/movies/query", dependencies=allow("ai"))
def movie_query(
    body: Annotated[dto.MovieQuery, Body()], user: OnboardedUser, db: DbSession
) -> dto.MovieList | dto.MovieFacts | dto.MovieProviders | dto.Upcoming | dto.PersonMovies:
    if isinstance(body, dto.SearchQuery):
        return internal.search(db, user, body)
    if isinstance(body, dto.DiscoverQuery):
        return internal.discover(db, user, body)
    if isinstance(body, dto.UpcomingQuery):
        return internal.upcoming(db, user)
    if isinstance(body, dto.PersonQuery):
        return internal.person(db, user, body)
    if body.action == "detail":
        return internal.detail(db, user, body.movie_id)
    return internal.providers(db, user, body.movie_id)


@router.get("/quiz/facts", dependencies=allow("game"))
def quiz_facts(
    db: DbSession,
    mode: Literal["all", "genre"],
    genre_id: Annotated[int | None, Query(ge=1, le=2**31 - 1)] = None,
    count: Annotated[int, Query(ge=1, le=10)] = 5,
) -> dto.QuizFacts:
    """Facts for Game's quiz (no user, no cookie): Game token only."""
    if (mode == "genre") != (genre_id is not None):
        raise invalid_query("genre_id", "genre 모드에서만 genre_id를 지정합니다.")
    names = {gid: name for gid, name in db.execute(select(Genre.id, Genre.name_ko))}
    if genre_id is not None and genre_id not in names:
        raise invalid_query("genre_id", "알 수 없는 장르입니다.")
    db.close()  # nothing more to read: no connection is held during the TMDB lookups
    return dto.QuizFacts(facts=build_quiz_facts(names, genre_id, count))


@router.get("/report/context", dependencies=allow("ai"))
def report_context(
    user: OnboardedUser,
    db: DbSession,
    year: Annotated[int | None, Query(ge=1900, le=2100)] = None,
) -> dto.ReportContext:
    return internal.context(db, user, year)
