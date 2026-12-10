from fastapi import FastAPI

from app.api.health import router as health_router
from app.api.quiz import router as quiz_router
from app.clients import clients
from app.core.config import settings
from app.core.errors import install
from app.quiz import QuizService

app = FastAPI(title="Foglio Game API")
app.state.quiz = QuizService(*clients(settings))
install(app)
app.include_router(health_router, prefix="/api")
app.include_router(quiz_router, prefix="/api")
