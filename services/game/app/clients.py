from typing import Protocol

import httpx2
from pydantic import ValidationError

from app.core.config import Settings
from app.core.errors import ApiError
from app.schemas import CreateSession, Facts, GeneratedQuiz, User


class AuthClient(Protocol):
    async def validate(self, cookie: str) -> User:
        """Web에서 원본 사용자 세션을 검증한다."""
        ...


class FactsClient(Protocol):
    async def fetch(self, selection: CreateSession) -> Facts:
        """Web의 검증된 사실만 가져온다."""
        ...


class GenerateClient(Protocol):
    async def generate(self, facts: Facts) -> GeneratedQuiz:
        """개인 정보 없이 검증 사실로만 문제를 요청한다."""
        ...


class InternalHttp:
    def __init__(self, base_url: str, header: str, token: str, *, ai: bool = False):
        # 서비스별 비밀값과 목적지를 고정해 사용자 입력의 개입을 막는다.
        self.base_url, self.header, self.token, self.ai = base_url, header, token, ai

    async def request(self, method: str, path: str, *, auth: bool = False, **kwargs):
        # 리다이렉트와 환경 프록시로 비밀 헤더가 새는 경로를 차단한다.
        unavailable = "AI_UNAVAILABLE" if self.ai else "UPSTREAM_UNAVAILABLE"
        if not self.header or not self.token:
            raise ApiError(503, unavailable, "내부 서비스 연결 설정이 필요합니다.")
        try:
            async with httpx2.AsyncClient(
                base_url=self.base_url,
                timeout=90.0 if self.ai else 5.0,
                follow_redirects=False,
                trust_env=False,
                cookies=kwargs.pop("cookies", None),
            ) as client:
                result = await client.request(
                    method, path, headers={self.header: self.token}, **kwargs
                )
        except httpx2.RequestError as exc:
            raise ApiError(503, unavailable, "잠시 후 다시 시도해 주세요.") from exc
        if auth and result.status_code == 401:
            raise ApiError(401, "AUTH_REQUIRED", "로그인이 필요합니다.")
        if self.ai and result.status_code == 502:
            # AI가 생성 결과를 자체 검증에서 거부한 경우(계약상 502)는 재생성 대상으로 넘긴다.
            raise ApiError(502, "UPSTREAM_ERROR", "생성 결과가 올바르지 않습니다.")
        if result.status_code >= 500:
            raise ApiError(503, unavailable, "잠시 후 다시 시도해 주세요.")
        if result.status_code == 409 and not self.ai:
            # 사용자가 고칠 수 있는 상태(예: 관람 기록 부족)는 코드와 문구를 그대로 전달한다.
            try:
                error = result.json()["error"]
                raise ApiError(409, str(error["code"])[:64], str(error["message"])[:200])
            except (ValueError, KeyError, TypeError):
                pass
        if result.status_code != 200:
            raise ApiError(502, "UPSTREAM_ERROR", "내부 서비스 응답이 올바르지 않습니다.")
        try:
            return result.json()
        except ValueError as exc:
            raise ApiError(502, "UPSTREAM_ERROR", "내부 서비스 응답이 올바르지 않습니다.") from exc


class WebAuthClient:
    def __init__(self, http: InternalHttp):
        # 인증 전용 호출에서만 쿠키를 허용한다.
        self.http = http

    async def validate(self, cookie: str) -> User:
        # 사용자 식별은 요청 본문 대신 Web 세션 응답에 맡긴다.
        data = await self.http.request(
            "POST", "/internal/auth/validate", auth=True, cookies={"foglio_session": cookie}
        )
        try:
            return User.model_validate(data)
        except ValidationError as exc:
            raise ApiError(502, "UPSTREAM_ERROR", "인증 응답이 올바르지 않습니다.") from exc


class WebFactsClient:
    def __init__(self, http: InternalHttp):
        # 사용자 데이터가 없는 사실 조회 클라이언트를 구성한다.
        self.http = http

    async def fetch(self, selection: CreateSession, cookie: str | None = None) -> Facts:
        # 모드와 장르만 전송해 개인 기록의 유입을 막는다. watched 모드만 Web이 사용자의 관람 기록을
        # 쓰도록 세션 쿠키를 함께 보낸다(Game은 관람 기록을 받지 않는다).
        watched = selection.mode == "watched"
        data = await self.http.request(
            "GET",
            "/internal/quiz/facts",
            auth=watched,
            params={**selection.model_dump(exclude_none=True), "count": 5},
            cookies={"foglio_session": cookie} if watched and cookie else None,
        )
        try:
            return Facts.model_validate(data)
        except ValidationError as exc:
            raise ApiError(502, "UPSTREAM_ERROR", "영화 사실 응답이 올바르지 않습니다.") from exc


class AiGenerateClient:
    def __init__(self, http: InternalHttp):
        # 생성 목적지에는 별도의 서비스 비밀값을 사용한다.
        self.http = http

    async def generate(self, facts: Facts) -> GeneratedQuiz:
        # 스키마 오류는 상위 생성 루프에서 재생성 대상으로 처리한다.
        try:
            data = await self.http.request(
                "POST", "/internal/quiz/generate", json={**facts.model_dump(), "count": 5}
            )
        except ApiError as exc:
            if exc.status == 502:
                raise ValueError("생성 응답 형식 오류") from exc
            raise
        return GeneratedQuiz.model_validate(data)


def clients(settings: Settings):
    # 설정의 제안 헤더와 서비스별 비밀값을 각 어댑터에 주입한다.
    web = InternalHttp(
        settings.web_internal_url,
        settings.game_internal_auth_header,
        settings.game_web_internal_token,
    )
    ai = InternalHttp(
        settings.ai_internal_url,
        settings.game_internal_auth_header,
        settings.game_ai_internal_token,
        ai=True,
    )
    return WebAuthClient(web), WebFactsClient(web), AiGenerateClient(ai)
