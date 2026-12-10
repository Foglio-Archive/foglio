"""POST /api/ai/chat: Kino over SSE (Notion 03 §8, docs/contracts/FGL-09-kino.md).

Before the stream starts every failure is a JSON error (403/415 origin, 401/409 session,
422 body, 429 limits, 503 Web). After `start` the only failure form is one `error` event."""

import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from app.clients import web as web_client
from app.clients.web import COOKIE, WebError, valid_session
from app.core.config import settings
from app.core.errors import ApiError, request_id
from app.core.limits import ChatLimiter
from app.schemas.chat import ChatRequest
from app.services import orchestrator, sse
from app.services.orchestrator import TIMEOUT, UNAVAILABLE, Cancelled, Chat, ChatFailure

router = APIRouter(prefix="/ai", tags=["ai"])
limiter = ChatLimiter(
    settings.kino_user_per_minute, settings.kino_user_concurrency, settings.kino_service_concurrency
)
# Bedrock and Web calls block, so chats run here, never on the event loop. Sized to the
# service limit: an accepted chat always has a thread.
executor = ThreadPoolExecutor(settings.kino_service_concurrency, thread_name_prefix="kino")
_PORTS = {"http": 80, "https": 443}


def _origin(url: str) -> tuple[str, str, int] | None:
    try:
        parts = urlsplit(url.strip())
        port = parts.port or _PORTS.get(parts.scheme.lower())
    except ValueError:
        return None
    if not parts.hostname or port is None:
        return None
    return parts.scheme.lower(), parts.hostname.lower(), port


def same_origin(request: Request) -> None:
    """Web's CSRF rule for a cookie-authenticated POST: exact PUBLIC_BASE_URL origin, JSON."""
    source = request.headers.get("origin") or request.headers.get("referer")
    allowed = _origin(settings.public_base_url)
    if not source or allowed is None or _origin(source) != allowed:
        raise ApiError(403, "CSRF_REJECTED", "허용되지 않은 요청 출처입니다.", retryable=False)
    media = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media != "application/json":
        raise ApiError(415, "UNSUPPORTED_MEDIA_TYPE", "application/json 요청만 허용됩니다.")


def session_user(request: Request) -> tuple[str, str]:
    """(session cookie, user id) checked by Web; runs before the body is validated."""
    session = request.cookies.get(COOKIE)
    if not valid_session(session):
        raise ApiError(401, "AUTH_REQUIRED", "로그인이 필요합니다.")
    deadline = time.monotonic() + settings.web_timeout_seconds
    try:
        found = web_client.web.validate(session, request_id(request), deadline)
    except WebError as exc:
        if exc.status == 401:
            raise ApiError(401, "AUTH_REQUIRED", "로그인이 필요합니다.") from None
        raise ApiError(503, "UPSTREAM_UNAVAILABLE", "잠시 후 다시 시도해 주세요.") from None
    if not found.get("onboarding_completed"):
        raise ApiError(409, "ONBOARDING_REQUIRED", "초기 설정을 먼저 완료해 주세요.")
    return session, str(found["user_id"])


@router.post("/chat", dependencies=[Depends(same_origin)])
async def chat(
    request: Request,
    user: Annotated[tuple[str, str], Depends(session_user)],
    body: ChatRequest,
) -> StreamingResponse:
    session, user_id = user
    slots = limiter  # the limiter this request takes its slot from; released there only
    retry_after = slots.acquire(user_id)
    if retry_after is not None:
        raise ApiError(429, "RATE_LIMITED", "요청이 많아요. 잠시 후 다시 시도해 주세요.",
                       retry_after=retry_after)  # fmt: skip
    rid = request_id(request)
    cancel = threading.Event()
    job = Chat(web_client.web, session, rid,
               time.monotonic() + settings.kino_deadline_seconds, cancel)  # fmt: skip
    history = [m.model_dump() for m in body.messages]
    try:
        future = executor.submit(orchestrator.run, job, history)
    except RuntimeError:  # executor shut down
        slots.release(user_id)
        raise ApiError(503, "AI_UNAVAILABLE", "잠시 후 다시 시도해 주세요.") from None
    # The slot is freed when the thread is really done, even if the client left long before.
    # Bound to `slots`, not looked up again: a worker that outlives its request must never
    # release a slot in a limiter that was replaced meanwhile (FGL-09 CI #72).
    future.add_done_callback(lambda _: slots.release(user_id))
    return StreamingResponse(
        stream(job, future),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Request-ID": rid, "X-Accel-Buffering": "no"},
    )


async def stream(job: Chat, future):
    """SSE for one chat. The response ends by the chat's absolute deadline even when the
    worker is still inside a Bedrock or Web call that cannot be interrupted: the stream sends
    a retryable timeout error and drops whatever the worker returns later. The worker sees the
    deadline (and the cancel flag) before its next call and stops; its slot is released only
    when its thread really ends (done callback in chat())."""
    rid = job.request_id
    pending = asyncio.wrap_future(future)
    try:
        yield sse.event("start", {"request_id": rid})
        while (left := job.deadline - time.monotonic()) > 0:
            beat = settings.kino_heartbeat_seconds < left  # else this wait ends at the deadline
            done, _ = await asyncio.wait(
                {pending}, timeout=settings.kino_heartbeat_seconds if beat else left
            )
            if done:
                break
            if beat:
                yield sse.HEARTBEAT
        if not pending.done():
            orchestrator.log.warning("kino deadline request_id=%s", rid)
            yield sse.event("error", {"code": TIMEOUT[0], "message": TIMEOUT[1],
                                      "retryable": True})  # fmt: skip
            return
        try:
            outcome = pending.result()
        except ChatFailure as failure:
            yield sse.event("error", {"code": failure.code, "message": failure.message,
                                      "retryable": failure.retryable})  # fmt: skip
            return
        except Cancelled:
            return
        except Exception as exc:  # type only: no trace or data in logs or the stream
            orchestrator.log.error("kino worker failed request_id=%s error=%s", rid,
                                   type(exc).__name__)  # fmt: skip
            yield sse.event("error", {"code": UNAVAILABLE[0], "message": UNAVAILABLE[1],
                                      "retryable": True})  # fmt: skip
            return
        for piece in sse.chunks(outcome.text):
            yield sse.event("delta", {"text": piece})
        if outcome.items:
            yield sse.event("movies", {"items": outcome.items})
        yield sse.event("done", {"finish_reason": "stop"})
    finally:
        job.cancel.set()  # disconnect, deadline or normal end: no further call starts
