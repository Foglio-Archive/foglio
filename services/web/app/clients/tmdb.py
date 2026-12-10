"""TMDB v3 client. Only the Web service calls TMDB (see AGENTS.md service boundaries).

Bearer token auth, 5 s timeout, at most 2 retries on 429/5xx/network errors with
exponential backoff + jitter (Retry-After honoured, capped), and a cap on concurrent calls.
Never logs the token, headers or upstream bodies.
"""

import json
import logging
import random
import re
import threading
import time
from collections.abc import Callable
from typing import Any

import urllib3

from app.core.cache import LoadTimeout, cache
from app.core.config import settings
from app.core.errors import ApiError

log = logging.getLogger("app.tmdb")

BASE_URL = "https://api.themoviedb.org/3"
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
MAX_RETRIES = 2
MAX_RETRY_WAIT = 5.0  # seconds; a longer Retry-After fails fast instead of holding the request

# Cache TTLs (seconds), 03. API 상세 설계 §11.
TTL_LIST = 300
TTL_DETAIL = 1800
TTL_RELEASE_OTT = 3600
TTL_META = 86400

LANGUAGE = "ko-KR"
REGION = "KR"


class TmdbError(ApiError):
    """Any TMDB failure; already shaped as an API error."""


class TmdbNotFound(TmdbError):
    def __init__(self) -> None:
        super().__init__(404, "NOT_FOUND", "요청한 정보를 찾을 수 없습니다.")


class TmdbUnavailable(TmdbError):
    def __init__(self) -> None:
        super().__init__(
            503,
            "UPSTREAM_UNAVAILABLE",
            "영화 정보를 잠시 불러올 수 없습니다. 다시 시도해 주세요.",
            retry_after=5,
        )


class TmdbBadResponse(TmdbError):
    def __init__(self) -> None:
        super().__init__(502, "UPSTREAM_ERROR", "영화 정보 응답이 올바르지 않습니다.")


_SAFE_PATH = re.compile(r"^/[a-z_/]+(/\d+)?(/[a-z_/]+)?$")


class TmdbClient:
    def __init__(
        self,
        token: str,
        timeout: float,
        max_concurrency: int,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._token = token
        self._timeout = timeout
        self._slots = threading.BoundedSemaphore(max_concurrency)
        self._http = urllib3.PoolManager(
            maxsize=max_concurrency, timeout=urllib3.Timeout(total=timeout), retries=False
        )
        self._sleep = sleep

    def close(self) -> None:
        self._http.clear()

    def get(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        ttl: int = 0,
        check: Callable[[dict], object] | None = None,
    ) -> dict:
        """GET a JSON object. With ttl, successful responses are shared via the cache.

        check(body) runs before caching: a body it rejects (TmdbBadResponse) is not cached.
        """
        query = tuple(sorted((k, str(v)) for k, v in (params or {}).items() if v is not None))

        def load() -> dict:
            body = self._fetch(path, query)
            if check is not None:
                check(body)
            return body

        if not ttl:
            return load()
        try:
            return cache.get_or_load(("tmdb", path, query), ttl, load)
        except LoadTimeout:
            log.warning("tmdb shared load timed out path=%s", path)
            raise TmdbUnavailable() from None

    def _fetch(self, path: str, query: tuple[tuple[str, str], ...]) -> dict:
        if not _SAFE_PATH.match(path):
            raise ValueError(f"unexpected TMDB path: {path!r}")
        if not self._token:
            log.warning("tmdb not configured: TMDB_API_TOKEN is empty")
            raise TmdbUnavailable()
        headers = {"Authorization": f"Bearer {self._token}", "Accept": "application/json"}
        for attempt in range(MAX_RETRIES + 1):
            if not self._slots.acquire(timeout=self._timeout):
                log.warning("tmdb concurrency limit reached path=%s", path)
                raise TmdbUnavailable()
            try:
                res = self._http.request(
                    "GET", BASE_URL + path, fields=dict(query), headers=headers
                )
            except urllib3.exceptions.HTTPError as exc:
                status, retry_after = None, None
                log.warning("tmdb request error %s path=%s", type(exc).__name__, path)
            else:
                status, retry_after = res.status, res.headers.get("Retry-After")
            finally:
                self._slots.release()

            if status == 200:
                return _json_object(res.data, path)
            if status == 404:
                raise TmdbNotFound()
            if status is not None and status not in RETRY_STATUSES:
                log.warning("tmdb rejected request status=%s path=%s", status, path)
                if status in (401, 403):
                    raise TmdbUnavailable()  # token problem: not the client's fault
                raise TmdbBadResponse()
            if attempt == MAX_RETRIES:
                break
            wait = _retry_wait(retry_after, attempt)
            if wait is None:
                break
            self._sleep(wait)
        log.warning("tmdb unavailable path=%s attempts=%s", path, attempt + 1)
        raise TmdbUnavailable()


def _retry_wait(retry_after: str | None, attempt: int) -> float | None:
    """Seconds to wait before the next try, or None when the server asks for too long."""
    if retry_after is not None:
        try:
            wait = float(retry_after)
        except ValueError:
            wait = 0.0
        return wait if wait <= MAX_RETRY_WAIT else None
    return 0.25 * 2**attempt + random.uniform(0, 0.25)


def _json_object(data: bytes, path: str) -> dict:
    try:
        body = json.loads(data)
    except ValueError:
        body = None
    if not isinstance(body, dict):
        log.warning("tmdb returned a non-object body path=%s", path)
        raise TmdbBadResponse()
    return body


tmdb = TmdbClient(
    settings.tmdb_api_token.get_secret_value(),
    settings.tmdb_timeout_seconds,
    settings.tmdb_max_concurrency,
)
