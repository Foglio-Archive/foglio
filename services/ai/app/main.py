import logging

from fastapi import FastAPI

from app.api.chat import router as chat_router
from app.api.health import router as health_router
from app.api.internal import router as internal_router
from app.api.taste import router as taste_router
from app.core import errors
from app.core.config import settings

# app.* loggers (one metrics line per chat) next to uvicorn's own output.
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

app = FastAPI(title="Foglio AI API", debug=settings.app_env == "development")
errors.install(app)
app.include_router(health_router, prefix="/api")
app.include_router(chat_router, prefix="/api")
app.include_router(taste_router, prefix="/api")
app.include_router(internal_router)  # /internal/*: Game only, never via the ALB
