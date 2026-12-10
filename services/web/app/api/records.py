from typing import Annotated, Literal

from fastapi import APIRouter, Query, status

from app.api.movies import MovieId, PageNo, PageSize
from app.schemas import movies as movie_dto
from app.schemas import records as dto
from app.services import records
from app.services.auth import DbSession, OnboardedUser

router = APIRouter(prefix="/me", tags=["records"])
NO_CONTENT = {"status_code": status.HTTP_204_NO_CONTENT}


@router.get("/watched")
def list_watched(
    user: OnboardedUser,
    db: DbSession,
    sort: Literal["recent", "oldest", "personal_rating", "tmdb_rating"] = "recent",
    page: PageNo = 1,
    page_size: PageSize = 20,
) -> dto.WatchedPage:
    return records.list_watched(db, user, sort, page, page_size)


@router.put("/watched/{movie_id}")
def put_watched(movie_id: MovieId, user: OnboardedUser, db: DbSession) -> dto.MovieRecord:
    return records.put_watched(db, user, movie_id)


@router.delete("/watched/{movie_id}", **NO_CONTENT)
def delete_watched(movie_id: MovieId, user: OnboardedUser, db: DbSession) -> None:
    records.delete_watched(db, user, movie_id)


@router.put("/watched/{movie_id}/rating")
def put_rating(
    movie_id: MovieId, body: dto.RatingPut, user: OnboardedUser, db: DbSession
) -> dto.MovieRecord:
    return records.put_rating(db, user, movie_id, body.rating)


@router.delete("/watched/{movie_id}/rating", **NO_CONTENT)
def delete_rating(movie_id: MovieId, user: OnboardedUser, db: DbSession) -> None:
    records.delete_rating(db, user, movie_id)


@router.get("/watchlist")
def list_watchlist(
    user: OnboardedUser,
    db: DbSession,
    scope: Literal["all", "my_ott"] = "all",
    provider_codes: Annotated[str | None, Query(max_length=200)] = None,
    sort: Literal["recent", "title", "rating", "release_desc"] = "recent",
    page: PageNo = 1,
    page_size: PageSize = 20,
) -> movie_dto.Page[dto.WatchlistItem]:
    return records.list_watchlist(
        db,
        user,
        scope=scope,
        provider_codes=provider_codes,
        sort=sort,
        page=page,
        page_size=page_size,
    )


@router.put("/watchlist/{movie_id}")
def put_watchlist(movie_id: MovieId, user: OnboardedUser, db: DbSession) -> dto.MovieRecord:
    return records.put_watchlist(db, user, movie_id)


@router.delete("/watchlist/{movie_id}", **NO_CONTENT)
def delete_watchlist(movie_id: MovieId, user: OnboardedUser, db: DbSession) -> None:
    records.delete_watchlist(db, user, movie_id)
