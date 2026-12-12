import logging

from fastapi import FastAPI

from app.api.chat import router as chat_router
from app.api.health import router as health_router
from app.api.internal import router as internal_router
from app.api.suggest import router as suggest_router
from app.api.taste import router as taste_router
from app.core import errors

# app.* loggers (one metrics line per chat) next to uvicorn's own output.
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

# debug는 어느 환경에서도 끈다(Web과 같은 기준).
# Starlette debug 페이지가 traceback을 응답에 그대로 노출한다.
app = FastAPI(title="Foglio AI API")
errors.install(app)
app.include_router(health_router, prefix="/api")
app.include_router(chat_router, prefix="/api")
app.include_router(taste_router, prefix="/api")
app.include_router(suggest_router, prefix="/api")
app.include_router(internal_router)  # /internal/*: Game only, never via the ALB
