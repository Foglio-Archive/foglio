from fastapi import FastAPI

from app.api.auth import router as auth_router
from app.api.catalog import router as catalog_router
from app.api.health import router as health_router
from app.api.me import router as me_router
from app.core import errors

# debug stays off in every environment: Starlette debug pages would leak tracebacks.
app = FastAPI(title="Foglio Web API")
errors.install(app)
for router in (health_router, auth_router, me_router, catalog_router):
    app.include_router(router, prefix="/api")
