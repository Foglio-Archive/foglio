"""POST /api/ai/search/suggest (FGL-16-B, docs/contracts/FGL-16-B-search-person.md §5).

Same gate as Kino and taste: exact-origin JSON POST, session checked by Web, onboarding done,
the shared per-user and service limiter and executor. After the gate every failure (model
error, timeout, bad output) is 200 with no suggestion: the screen just hides the hint."""

import asyncio
import time
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StringConstraints

from app.api import chat as chat_api
from app.core.errors import ApiError, request_id
from app.services import suggest

router = APIRouter(prefix="/ai", tags=["ai"])
SECONDS = 10.0


class SuggestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    q: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


@router.post("/search/suggest", dependencies=[Depends(chat_api.same_origin)])
async def search_suggest(
    request: Request,
    user: Annotated[tuple[str, str], Depends(chat_api.session_user)],
    body: SuggestRequest,
) -> JSONResponse:
    _, user_id = user
    slots = chat_api.limiter  # bound: the slot goes back to this limiter only
    retry_after = slots.acquire(user_id)
    if retry_after is not None:
        raise ApiError(429, "RATE_LIMITED", "요청이 많아요. 잠시 후 다시 시도해 주세요.",
                       retry_after=retry_after)  # fmt: skip
    rid = request_id(request)
    deadline = time.monotonic() + SECONDS
    headers = {"Cache-Control": "no-store", "X-Request-ID": rid}
    try:
        future = chat_api.executor.submit(suggest.suggest, body.q, rid, deadline)
    except RuntimeError:  # executor shut down
        slots.release(user_id)
        return JSONResponse(suggest.NONE, headers=headers)
    future.add_done_callback(lambda _: slots.release(user_id))  # when the worker really ends
    try:
        result = await asyncio.wait_for(asyncio.shield(asyncio.wrap_future(future)), SECONDS)
    except Exception as exc:  # timeout or an unexpected worker error: no suggestion
        suggest.log.warning("suggest failed request_id=%s error=%s", rid, type(exc).__name__)
        result = suggest.NONE
    return JSONResponse(result, headers=headers)
