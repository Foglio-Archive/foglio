from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    # Browser origin allowed to POST /api/ai/chat (same rule as Web's CSRF check).
    public_base_url: str = "http://localhost:3000"

    # Model provider (FGL-09-B-R3). openai = GPT-6 Luna over the OpenAI Responses API; bedrock
    # (the default, so an environment that never chose OpenAI keeps working) = Bedrock Converse.
    # The key is declared before the provider so the provider check can read it without the
    # key ever appearing in a validation error.
    openai_api_key: SecretStr = SecretStr("")
    ai_provider: Literal["openai", "bedrock"] = "bedrock"
    openai_model_id: str = "gpt-6-luna"
    # Per-feature overrides; empty = openai_model_id.
    openai_chat_model_id: str = ""
    openai_taste_model_id: str = ""
    openai_quiz_model_id: str = ""
    openai_suggest_model_id: str = ""
    # low for all three: medium scored no better for Kino (1.57 vs 1.62) at 2x the latency and
    # cost (docs/evidence/FGL-09-B-R3.md); high and above are not used.
    openai_chat_reasoning_effort: Literal["none", "low", "medium"] = "low"
    openai_taste_reasoning_effort: Literal["none", "low", "medium"] = "low"
    openai_quiz_reasoning_effort: Literal["none", "low", "medium"] = "low"
    # Search typo suggestion (FGL-16-B): one short spelling fix, no reasoning needed.
    openai_suggest_reasoning_effort: Literal["none", "low", "medium"] = "none"

    # Bedrock (Notion 06 §3). Credentials come from the default AWS chain (Pod Identity on EKS).
    bedrock_region: str = "ap-northeast-2"
    bedrock_model_id: str = "global.amazon.nova-2-lite-v1:0"
    # Per-feature overrides (R3); empty = bedrock_model_id. Nova Pro in ap-northeast-2 is the APAC
    # inference profile apac.amazon.nova-pro-v1:0 (no in-Region on-demand).
    bedrock_chat_model_id: str = ""
    bedrock_taste_model_id: str = ""
    bedrock_quiz_model_id: str = ""
    bedrock_suggest_model_id: str = ""
    # Sent only to OpenAI GPT models; high and above are not used (cost, latency).
    bedrock_reasoning_effort: Literal["none", "low", "medium"] = "low"
    kino_temperature: float = 0.5
    kino_max_tokens: int = 1024
    taste_temperature: float = 0.3
    taste_max_tokens: int = 1024
    quiz_temperature: float = 0.2
    quiz_max_tokens: int = 2048

    # Per request: one absolute deadline covers every Web and model call.
    kino_deadline_seconds: float = 90.0
    # One quiz generation (Game allows 90 s for up to 3 of them, so one call gets less).
    quiz_deadline_seconds: float = 60.0
    kino_max_model_calls: int = 6
    kino_max_tool_calls: int = 5
    kino_max_candidates: int = 20
    kino_heartbeat_seconds: float = 15.0

    # Limits: per user per minute, per user at once, whole service at once.
    kino_user_per_minute: int = 10
    kino_user_concurrency: int = 1
    kino_service_concurrency: int = 4

    # Web internal API (03 §11.1): same variable name as on the Web side.
    web_internal_url: str = "http://web:8000"
    ai_web_internal_token: SecretStr = SecretStr("")
    # Game -> AI /internal/quiz/generate (header X-Foglio-Game-Token); empty = refused.
    game_ai_internal_token: SecretStr = SecretStr("")
    web_timeout_seconds: float = 5.0

    @field_validator("bedrock_reasoning_effort", mode="before")
    @classmethod
    def _effort(cls, value):
        return value or "low"  # BEDROCK_REASONING_EFFORT= (empty, as in .env.example)

    @field_validator("ai_provider", mode="before")
    @classmethod
    def _provider(cls, value, info):
        value = value or "bedrock"  # AI_PROVIDER= (empty) keeps the Bedrock default
        key = info.data.get("openai_api_key")
        if value == "openai" and not (key and key.get_secret_value()):
            raise ValueError("AI_PROVIDER=openai needs OPENAI_API_KEY")  # the key is not echoed
        return value

    @field_validator("openai_chat_reasoning_effort", mode="before")
    @classmethod
    def _chat_effort(cls, value):
        return value or "low"

    @field_validator("openai_taste_reasoning_effort", "openai_quiz_reasoning_effort", mode="before")
    @classmethod
    def _effort_low(cls, value):
        return value or "low"

    @field_validator("openai_suggest_reasoning_effort", mode="before")
    @classmethod
    def _effort_none(cls, value):
        return value or "none"


settings = Settings()
