from urllib.parse import urlsplit

from fastapi import Request

from app.core.config import settings
from app.core.errors import ApiError

_PORTS = {"http": 80, "https": 443}


def _origin(url: str) -> tuple[str, str, int] | None:
    # 스킴, 호스트, 포트(기본 포트 보정)로 출처를 비교 가능한 값으로 바꾼다.
    try:
        parts = urlsplit(url.strip())
        port = parts.port or _PORTS.get(parts.scheme.lower())
    except ValueError:
        return None
    if not parts.hostname or port is None:
        return None
    return parts.scheme.lower(), parts.hostname.lower(), port


def same_origin(request: Request) -> None:
    # 쿠키 인증 변경 요청이 공개 주소와 같은 출처에서 왔는지 검사한다(Web, AI와 동일 규칙).
    source = request.headers.get("origin") or request.headers.get("referer")
    allowed = _origin(settings.public_base_url)
    if not source or allowed is None or _origin(source) != allowed:
        raise ApiError(403, "CSRF_REJECTED", "허용되지 않은 요청 출처입니다.")
    # 본문이 없는 요청(DELETE 등)은 형식 검사를 건너뛴다.
    has_body = request.headers.get("transfer-encoding") is not None or (
        request.headers.get("content-length", "0").strip() not in ("", "0")
    )
    media = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if has_body and media != "application/json":
        raise ApiError(415, "UNSUPPORTED_MEDIA_TYPE", "application/json 요청만 허용됩니다.")
