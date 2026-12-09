from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.api.movies import PageNo, PageSize
from app.schemas import home as dto
from app.services import home
from app.services.auth import DbSession, OnboardedUser

router = APIRouter(prefix="/home", tags=["home"])


@router.get("/sections/{section}")
def home_section(
    section: dto.SectionName,
    user: OnboardedUser,
    db: DbSession,
    page: PageNo = 1,
    page_size: PageSize = 20,
    period: Literal["day", "week"] | None = None,
    provider_codes: Annotated[str | None, Query(max_length=200)] = None,
    genre_id: Annotated[int | None, Query(ge=1, le=2**31 - 1)] = None,
    theme_id: Literal["lingering", "space", "visual"] | None = None,
) -> dto.SectionPage:
    return home.section(
        db,
        user,
        section,
        page=page,
        page_size=page_size,
        period=period,
        provider_codes=provider_codes,
        genre_id=genre_id,
        theme_id=theme_id,
    )
