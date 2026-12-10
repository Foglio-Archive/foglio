"""Internal AI routes for Game (03 §11.1). Mounted at /internal, outside /api: neither the ALB
nor the Next.js rewrites forward it, and every call needs Game's AI service token."""

import asyncio
import hmac
import time

from fastapi import APIRouter, Depends, Request

from app.api import chat as chat_api
from app.core.config import settings
from app.core.errors import ApiError, request_id
from app.services import quiz

GAME_HEADER = "x-foglio-game-token"  # Game's GAME_INTERNAL_AUTH_HEADER default
_FORBIDDEN = (403, "INTERNAL_FORBIDDEN", "허용되지 않은 내부 요청입니다.")


def game_only(request: Request) -> None:
    """Runs before the body is read. An unset secret refuses everyone (no bypass)."""
    sent = request.headers.get(GAME_HEADER, "")
    expected = settings.game_ai_internal_token.get_secret_value()
    if not (sent and expected and hmac.compare_digest(sent.encode(), expected.encode())):
        raise ApiError(*_FORBIDDEN, retryable=False)


router = APIRouter(prefix="/internal", tags=["internal"], include_in_schema=False)


@router.post("/quiz/generate", dependencies=[Depends(game_only)])
async def quiz_generate(request: Request, body: quiz.GenerateRequest) -> dict:
    # One service-wide slot (no user and no made-up user id), shared with chat and taste so
    # Bedrock never runs more than kino_service_concurrency calls at once.
    slots = chat_api.limiter
    retry_after = slots.acquire_service()
    if retry_after is not None:
        raise ApiError(*quiz.UNAVAILABLE, retry_after=retry_after)
    rid = request_id(request)
    deadline = time.monotonic() + settings.quiz_deadline_seconds
    try:
        future = chat_api.executor.submit(quiz.generate, body, rid, deadline)
    except RuntimeError:
        slots.release_service()
        raise ApiError(*quiz.UNAVAILABLE) from None
    future.add_done_callback(lambda _: slots.release_service())  # when the call really ends
    try:
        return await asyncio.wait_for(
            asyncio.shield(asyncio.wrap_future(future)), deadline - time.monotonic()
        )
    except TimeoutError:
        raise ApiError(*quiz.UNAVAILABLE) from None
