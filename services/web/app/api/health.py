from fastapi import APIRouter, Response, status
from sqlalchemy.exc import SQLAlchemyError

from app.core.db import engine
from app.core.migrations import is_at_head

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
def ready(response: Response) -> dict[str, str]:
    try:
        with engine.connect() as conn:
            migrated = is_at_head(conn)
    except SQLAlchemyError:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable", "database": "error"}
    if not migrated:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable", "database": "ok", "migration": "pending"}
    return {"status": "ok", "database": "ok", "migration": "ok"}
