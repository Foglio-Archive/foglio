"""Web internal API client (03 §11.1). urllib3 comes with boto3, so no extra dependency.

Only the user's foglio_session cookie and the AI service token are sent; neither ever reaches
the model. Each call is bounded by min(5 s, time left before the chat deadline)."""

import json
import re
import time
from typing import Any

import urllib3

from app.core.config import settings

COOKIE = "foglio_session"
_TOKEN = re.compile(r"^[A-Za-z0-9_\-.~]{1,256}$")  # no header injection through the cookie
_RETRY_STATUS = {502, 503, 504}


class WebError(Exception):
    """status/code from Web, or 503 UPSTREAM_UNAVAILABLE when Web could not be reached."""

    def __init__(self, status: int, code: str) -> None:
        super().__init__(f"{status} {code}")
        self.status, self.code = status, code


def valid_session(value: str | None) -> bool:
    return bool(value and _TOKEN.match(value))


class WebClient:
    def __init__(self, base_url: str, token: str, timeout: float) -> None:
        self.base_url, self.token, self.timeout = base_url.rstrip("/"), token, timeout
        self.http = urllib3.PoolManager(maxsize=8, retries=False)

    def _call(
        self,
        method: str,
        path: str,
        session: str,
        request_id: str,
        deadline: float,
        body: dict | None = None,
    ) -> Any:
        if not self.token:
            raise WebError(503, "UPSTREAM_UNAVAILABLE")  # not configured: never skip auth
        headers = {
            "X-Foglio-AI-Token": self.token,
            "Cookie": f"{COOKIE}={session}",
            "X-Request-ID": request_id,
            "Accept": "application/json",
        }
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body, ensure_ascii=False).encode()
        for attempt in (1, 2):  # one retry for connection errors and 502/503/504
            left = deadline - time.monotonic()
            if left <= 0.2:
                raise WebError(503, "UPSTREAM_UNAVAILABLE")
            limit = min(self.timeout, left)
            try:
                res = self.http.request(
                    method,
                    self.base_url + path,
                    body=data,
                    headers=headers,
                    timeout=urllib3.Timeout(connect=limit, read=limit),
                    redirect=False,
                )
            except urllib3.exceptions.HTTPError:
                if attempt == 2:
                    raise WebError(503, "UPSTREAM_UNAVAILABLE") from None
                continue
            if res.status in _RETRY_STATUS and attempt == 1 and deadline - time.monotonic() > 1:
                continue
            return self._parse(res)
        raise WebError(503, "UPSTREAM_UNAVAILABLE")  # pragma: no cover

    @staticmethod
    def _parse(res: urllib3.BaseHTTPResponse) -> Any:
        try:
            payload = json.loads(res.data or b"null")
        except ValueError:
            payload = None
        if res.status >= 400:
            error = payload.get("error") if isinstance(payload, dict) else None
            code = error.get("code") if isinstance(error, dict) else None
            raise WebError(res.status, code if isinstance(code, str) else "UPSTREAM_ERROR")
        if not isinstance(payload, dict):
            raise WebError(502, "UPSTREAM_ERROR")
        return payload

    def validate(self, session: str, request_id: str, deadline: float) -> dict:
        return self._call("POST", "/internal/auth/validate", session, request_id, deadline)

    def query(self, session: str, request_id: str, deadline: float, body: dict) -> dict:
        return self._call("POST", "/internal/movies/query", session, request_id, deadline, body)

    def context(
        self, session: str, request_id: str, deadline: float, year: int | None = None
    ) -> dict:
        path = "/internal/report/context" + (f"?year={int(year)}" if year is not None else "")
        return self._call("GET", path, session, request_id, deadline)


web = WebClient(
    settings.web_internal_url,
    settings.ai_web_internal_token.get_secret_value(),
    settings.web_timeout_seconds,
)
