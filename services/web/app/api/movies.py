from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query

from app.schemas import movies as dto
from app.services import movies
from app.services.auth import DbSession, OnboardedUser

router = APIRouter(prefix="/movies", tags=["movies"])

PageNo = Annotated[int, Query(ge=1, le=10_000)]
PageSize = Annotated[int, Query(ge=1, le=50)]
MovieId = Annotated[int, Path(ge=1, le=2**31 - 1)]


@router.get("")
def search_movies(
    user: OnboardedUser,
    db: DbSession,
    q: Annotated[str | None, Query(max_length=100)] = None,
    genre_ids: Annotated[str | None, Query(max_length=200)] = None,
    scope: Literal["all", "my_ott"] = "all",
    provider_codes: Annotated[str | None, Query(max_length=200)] = None,
    sort: Literal["popular", "rating", "release_desc", "release_asc"] = "popular",
    page: PageNo = 1,
    page_size: PageSize = 20,
) -> dto.SearchPage[dto.MovieSummary]:
    return movies.search(
        db,
        user,
        q=q,
        genre_ids=genre_ids,
        scope=scope,
        provider_codes=provider_codes,
        sort=sort,
        page=page,
        page_size=page_size,
    )


@router.get("/{movie_id}")
def movie_detail(movie_id: MovieId, user: OnboardedUser, db: DbSession) -> dto.MovieDetail:
    return movies.detail(db, user, movie_id)


@router.get("/{movie_id}/similar")
def similar_movies(
    movie_id: MovieId,
    user: OnboardedUser,
    db: DbSession,
    page: PageNo = 1,
    page_size: PageSize = 20,
) -> dto.Page[dto.MovieSummary]:
    return movies.similar(db, user, movie_id, page, page_size)
