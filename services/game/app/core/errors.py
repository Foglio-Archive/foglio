import re
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, retry_after: int | None = None):
        # 외부 응답과 내부 오류 원문을 분리한다.
        self.status = status
        self.code = code
        self.message = message
        self.retry_after = retry_after


def response(request: Request, status: int, code: str, message: str, fields=None, retry=None):
    # 오류마다 동일한 추적 ID와 캐시 금지 헤더를 보장한다.
    request_id = getattr(request.state, "request_id", uuid4().hex)
    headers = {"Cache-Control": "no-store", "X-Request-ID": request_id}
    if retry is not None:
        headers["Retry-After"] = str(max(1, retry))
    return JSONResponse(
        {
            "error": {
                "code": code,
                "message": message,
                "fields": fields or {},
                "request_id": request_id,
            }
        },
        status_code=status,
        headers=headers,
    )


def install(app: FastAPI):
    # 기본 422와 예외도 Web 오류 형식으로 통일한다.
    @app.middleware("http")
    async def context(request: Request, call_next):
        # 임의 헤더가 로그 추적 형식을 깨뜨리지 않게 제한한다.
        incoming = request.headers.get("X-Request-ID", "")
        request.state.request_id = (
            incoming if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", incoming) else uuid4().hex
        )
        result = await call_next(request)
        result.headers["Cache-Control"] = "no-store"
        result.headers["X-Request-ID"] = request.state.request_id
        return result

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError):
        # 알려진 실패의 상태 코드와 재시도 안내를 보존한다.
        return response(request, exc.status, exc.code, exc.message, retry=exc.retry_after)

    @app.exception_handler(RequestValidationError)
    async def validation(request: Request, exc: RequestValidationError):
        # 입력값과 내부 검증 원문을 오류 응답에 포함하지 않는다.
        fields = {
            ".".join(map(str, e["loc"][1:])) or "body": "입력값을 확인해 주세요."
            for e in exc.errors()
        }
        return response(request, 422, "VALIDATION_ERROR", "입력값을 확인해 주세요.", fields)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        # 라우터 기본 오류에서도 공통 응답을 유지한다.
        code = "NOT_FOUND" if exc.status_code == 404 else "HTTP_ERROR"
        return response(request, exc.status_code, code, "요청을 처리할 수 없습니다.")

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        # 예상 밖 오류의 스택과 비밀값 노출을 막는다.
        return response(request, 500, "INTERNAL_ERROR", "서버 오류가 발생했습니다.")
