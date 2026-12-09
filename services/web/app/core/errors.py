"""Common error body {"error": {code, message, fields, request_id}} for every failure."""

import logging
import re
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.csrf import csrf_rejection
from app.core.db import is_busy

log = logging.getLogger("app.errors")

_REQUEST_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")
_HTTP_CODES = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}


class ApiError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        fields: dict[str, str] | None = None,
        retry_after: int | None = None,
    ) -> None:
        self.status, self.code, self.message = status, code, message
        self.fields = fields or {}
        self.retry_after = retry_after


def error_response(
    request: Request,
    status: int,
    code: str,
    message: str,
    fields: dict[str, str] | None = None,
    retry_after: int | None = None,
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None) or uuid.uuid4().hex
    headers = {"Cache-Control": "no-store", "X-Request-ID": request_id}
    if retry_after is not None:
        headers["Retry-After"] = str(max(1, retry_after))
    body = {"code": code, "message": message, "fields": fields or {}, "request_id": request_id}
    return JSONResponse({"error": body}, status_code=status, headers=headers)


def _field_name(loc: tuple) -> str:
    # ("body", "password") -> "password"; the submitted value is never echoed back.
    parts = [str(p) for p in loc if p not in ("body", "query", "path", "header", "cookie")]
    return ".".join(parts) or "body"


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_context(request: Request, call_next):
        incoming = request.headers.get("x-request-id", "")
        request.state.request_id = incoming if _REQUEST_ID.match(incoming) else uuid.uuid4().hex
        rejection = csrf_rejection(request)
        if rejection:
            return error_response(request, *rejection)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError):
        return error_response(
            request, exc.status, exc.code, exc.message, exc.fields, exc.retry_after
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        fields: dict[str, str] = {}
        for err in exc.errors():
            fields.setdefault(_field_name(tuple(err.get("loc", ()))), err.get("msg", "invalid"))
        return error_response(request, 422, "VALIDATION_ERROR", "입력값을 확인해 주세요.", fields)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        code = _HTTP_CODES.get(exc.status_code, "HTTP_ERROR")
        return error_response(request, exc.status_code, code, "요청을 처리할 수 없습니다.")

    @app.exception_handler(OperationalError)
    async def _db(request: Request, exc: OperationalError):
        if is_busy(exc):
            log.warning("db busy request_id=%s", request.state.request_id)
            return error_response(
                request, 503, "DB_BUSY", "잠시 후 다시 시도해 주세요.", retry_after=1
            )
        return await _unhandled(request, exc)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        log.error(
            "unhandled %s request_id=%s",
            type(exc).__name__,
            getattr(request.state, "request_id", "-"),
        )
        return error_response(request, 500, "INTERNAL_ERROR", "서버 오류가 발생했습니다.")
