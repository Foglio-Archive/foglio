from typing import Annotated, Literal

from fastapi import APIRouter, Query, status

from app.api.movies import PageNo, PageSize
from app.api.people import PersonId
from app.schemas import artists as dto
from app.schemas.report import TasteReport
from app.services import artists, report
from app.services.auth import DbSession, OnboardedUser

router = APIRouter(prefix="/me", tags=["artists", "report"])


@router.get("/artists")
def list_artists(
    user: OnboardedUser,
    db: DbSession,
    role: Literal["all", "director", "actor"] = "all",
    sort: Literal["recent", "name", "watched_count"] = "recent",
    page: PageNo = 1,
    page_size: PageSize = 20,
) -> dto.ArtistPage:
    return artists.list_artists(db, user, role=role, sort=sort, page=page, page_size=page_size)


@router.put("/artists/{person_id}")
def put_artist(person_id: PersonId, user: OnboardedUser, db: DbSession) -> dto.FavoriteArtist:
    return artists.put_artist(db, user, person_id)


@router.delete("/artists/{person_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_artist(person_id: PersonId, user: OnboardedUser, db: DbSession) -> None:
    artists.delete_artist(db, user, person_id)


@router.get("/report")
def taste_report(
    user: OnboardedUser,
    db: DbSession,
    year: Annotated[int | None, Query(ge=1900, le=2100)] = None,
) -> TasteReport:
    return report.taste_report(db, user.id, year)
