import json

from fastapi import APIRouter
from sqlalchemy import select

from app.models import Genre, Provider
from app.schemas import catalog as dto
from app.services.auth import CurrentUser, DbSession
from app.services.settings import PROVIDER_ORDER

router = APIRouter(prefix="/catalog", tags=["catalog"])

TMDB_LOGO_BASE = "https://image.tmdb.org/t/p/w92"


@router.get("/genres")
def genres(_: CurrentUser, db: DbSession) -> list[dto.Genre]:
    rows = db.scalars(select(Genre).order_by(Genre.id))
    return [dto.Genre(id=g.id, name=g.name_ko) for g in rows]


@router.get("/providers")
def providers(_: CurrentUser, db: DbSession) -> list[dto.Provider]:
    rows = db.scalars(select(Provider).order_by(PROVIDER_ORDER))
    return [
        dto.Provider(
            code=p.code,
            name=p.name,
            tmdb_provider_ids=json.loads(p.tmdb_provider_ids_json),
            logo_url=f"{TMDB_LOGO_BASE}{p.logo_path}" if p.logo_path else None,
            available_for_filter=bool(p.available_for_filter),
        )
        for p in rows
    ]
