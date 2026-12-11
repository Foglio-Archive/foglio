from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.artists import router as artists_router
from app.api.auth import router as auth_router
from app.api.catalog import router as catalog_router
from app.api.health import router as health_router
from app.api.home import router as home_router
from app.api.internal import router as internal_router
from app.api.me import router as me_router
from app.api.movies import router as movies_router
from app.api.notifications import router as notifications_router
from app.api.people import router as people_router
from app.api.records import router as records_router
from app.clients.tmdb import tmdb
from app.core import errors
from app.jobs.release_notifications import scheduler


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    scheduler.start()  # daily release notifications (off with NOTIFICATION_SCHEDULER_ENABLED)
    yield
    # The batch thread must be gone before the TMDB client it uses is closed. If a run is
    # still inside a TMDB call after the bounded wait, the client is left for process exit
    # (the run has written nothing since the stop and its checkpoint did not move).
    if scheduler.stop():
        tmdb.close()  # release pooled upstream connections on shutdown


# debug stays off in every environment: Starlette debug pages would leak tracebacks.
app = FastAPI(title="Foglio Web API", lifespan=lifespan)
errors.install(app)
for router in (
    health_router,
    auth_router,
    me_router,
    catalog_router,
    movies_router,
    people_router,
    home_router,
    records_router,
    artists_router,
    notifications_router,
):
    app.include_router(router, prefix="/api")
app.include_router(internal_router)  # /internal/*: service-to-service only, never via the ALB
