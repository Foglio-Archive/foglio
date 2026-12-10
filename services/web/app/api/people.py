from typing import Annotated, Literal

from fastapi import APIRouter, Path

from app.api.movies import PageNo, PageSize
from app.schemas import movies as dto
from app.services import people
from app.services.auth import DbSession, OnboardedUser

router = APIRouter(prefix="/people", tags=["people"])

PersonId = Annotated[int, Path(ge=1, le=2**31 - 1)]


@router.get("/{person_id}")
def person_detail(person_id: PersonId, user: OnboardedUser, db: DbSession) -> dto.PersonDetail:
    return people.person_detail(db, user, person_id)


@router.get("/{person_id}/movies")
def person_movies(
    person_id: PersonId,
    user: OnboardedUser,
    db: DbSession,
    role: Literal["all", "actor", "director", "other"] = "all",
    watched: Literal["all", "yes", "no"] = "all",
    sort: Literal["release_desc", "release_asc", "popular", "rating"] = "release_desc",
    page: PageNo = 1,
    page_size: PageSize = 20,
) -> dto.Page[dto.FilmographyItem]:
    return people.person_movies(
        db, user, person_id, role=role, watched=watched, sort=sort, page=page, page_size=page_size
    )
