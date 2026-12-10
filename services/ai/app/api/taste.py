"""POST /api/ai/taste (Notion 03 §7): AnalyzeResult as plain JSON, not SSE.

Same gate as the chat: exact-origin JSON POST, session checked by Web, onboarding done, and
the same per-user (10/min, 1 at once) and service-wide (4) limiter and executor."""

import asyncio
import threading
import time
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.api import chat as chat_api
from app.clients import web as web_client
from app.core.config import settings
from app.core.errors import ApiError, request_id
from app.services import taste
from app.services.orchestrator import Cancelled, Chat, ChatFailure

router = APIRouter(prefix="/ai", tags=["ai"])


class TasteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    year: Annotated[int | None, Field(ge=1900, le=2100)] = None
    report_revision: Annotated[str, Field(min_length=1, max_length=128)]


@router.post("/taste", dependencies=[Depends(chat_api.same_origin)])
async def analyze(
    request: Request,
    user: Annotated[tuple[str, str], Depends(chat_api.session_user)],
    body: TasteRequest,
) -> JSONResponse:
    session, user_id = user
    slots = chat_api.limiter  # bound: the slot goes back to this limiter only
    retry_after = slots.acquire(user_id)
    if retry_after is not None:
        raise ApiError(429, "RATE_LIMITED", "요청이 많아요. 잠시 후 다시 시도해 주세요.",
                       retry_after=retry_after)  # fmt: skip
    rid = request_id(request)
    deadline = time.monotonic() + settings.kino_deadline_seconds
    job = Chat(web_client.web, session, rid, deadline, threading.Event())
    try:
        future = chat_api.executor.submit(taste.analyze, job, body.year, body.report_revision)
    except RuntimeError:
        slots.release(user_id)
        raise ApiError(*taste.AI_DOWN) from None
    future.add_done_callback(lambda _: slots.release(user_id))  # when the worker really ends
    try:
        result = await asyncio.wait_for(
            asyncio.shield(asyncio.wrap_future(future)), deadline - time.monotonic()
        )
    except TimeoutError:
        job.cancel.set()  # no further Web or model call; a late result is dropped
        raise ApiError(*taste.TIMEOUT) from None
    except ChatFailure as failure:  # the worker hit the deadline before its next call
        if failure.code == "AI_UNAVAILABLE":
            raise ApiError(*taste.TIMEOUT) from None
        raise ApiError(*taste.WEB_DOWN) from None
    except Cancelled:
        raise ApiError(*taste.TIMEOUT) from None
    return JSONResponse(result, headers={"Cache-Control": "no-store", "X-Request-ID": rid})
