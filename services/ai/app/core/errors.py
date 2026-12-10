"""Common error body {"error": {code, message, fields, request_id}} (same as Web, 03 §1.1)."""

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("app.errors")
_HTTP_CODES = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}


class ModelError(Exception):
    """Any model provider failure (Bedrock or OpenAI): auth, access, quota, throttling, timeout,
    an incomplete answer. Carries a short code only; logged by code and never shown."""


class ApiError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        retry_after: int | None = None,
        retryable: bool = True,
    ) -> None:
        self.status, self.code, self.message = status, code, message
        self.retry_after, self.retryable = retry_after, retryable


def request_id(request: Request) -> str:
    rid = getattr(request.state, "request_id", None)
    if not rid:
        rid = request.state.request_id = f"req-{uuid.uuid4().hex}"
    return rid


def error_response(
    request: Request,
    status: int,
    code: str,
    message: str,
    fields: dict[str, str] | None = None,
    retry_after: int | None = None,
) -> JSONResponse:
    rid = request_id(request)
    headers = {"Cache-Control": "no-store", "X-Request-ID": rid}
    if retry_after is not None:
        headers["Retry-After"] = str(max(1, retry_after))
    body = {"code": code, "message": message, "fields": fields or {}, "request_id": rid}
    return JSONResponse({"error": body}, status_code=status, headers=headers)


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError):
        return error_response(
            request, exc.status, exc.code, exc.message, retry_after=exc.retry_after
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        fields: dict[str, str] = {}
        for err in exc.errors():
            loc = [str(p) for p in err.get("loc", ()) if p != "body"]
            fields.setdefault(".".join(loc) or "body", err.get("msg", "invalid"))
        return error_response(request, 422, "VALIDATION_ERROR", "입력값을 확인해 주세요.", fields)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        code = _HTTP_CODES.get(exc.status_code, "HTTP_ERROR")
        return error_response(request, exc.status_code, code, "요청을 처리할 수 없습니다.")

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        log.error("unhandled %s request_id=%s", type(exc).__name__, request_id(request))
        return error_response(request, 500, "INTERNAL_ERROR", "서버 오류가 발생했습니다.")
