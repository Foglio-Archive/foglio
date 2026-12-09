"""Origin-based CSRF check for state-changing /api requests.

The allowed origin comes only from PUBLIC_BASE_URL; Host and Forwarded headers are ignored.
"""

from urllib.parse import urlsplit

from starlette.requests import Request

from app.core.config import settings

UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_DEFAULT_PORTS = {"http": 80, "https": 443}


def origin_of(url: str) -> tuple[str, str, int] | None:
    try:
        parts = urlsplit(url.strip())
        port = parts.port or _DEFAULT_PORTS.get(parts.scheme.lower())
    except ValueError:
        return None
    if not parts.scheme or not parts.hostname or port is None:
        return None
    return parts.scheme.lower(), parts.hostname.lower(), port


def csrf_rejection(request: Request) -> tuple[int, str, str] | None:
    """(status, code, message) when the request must be refused, else None."""
    if request.method not in UNSAFE_METHODS or not request.url.path.startswith("/api/"):
        return None
    source = request.headers.get("origin") or request.headers.get("referer")
    allowed = origin_of(settings.public_base_url)
    if not source or allowed is None or origin_of(source) != allowed:
        return 403, "CSRF_REJECTED", "허용되지 않은 요청 출처입니다."
    length = request.headers.get("content-length", "0")
    has_body = not length.isdigit() or int(length) > 0 or "transfer-encoding" in request.headers
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if has_body and media_type != "application/json":
        return 415, "UNSUPPORTED_MEDIA_TYPE", "application/json 요청만 허용됩니다."
    return None
