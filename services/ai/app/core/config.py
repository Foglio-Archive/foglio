from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    # Browser origin allowed to POST /api/ai/chat (same rule as Web's CSRF check).
    public_base_url: str = "http://localhost:3000"

    # Bedrock (Notion 06 §3). Credentials come from the default AWS chain (Pod Identity on EKS).
    bedrock_region: str = "ap-northeast-2"
    bedrock_model_id: str = "global.amazon.nova-2-lite-v1:0"
    kino_temperature: float = 0.5
    kino_max_tokens: int = 1024

    # Per request: one absolute deadline covers every Web and model call.
    kino_deadline_seconds: float = 90.0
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
    web_timeout_seconds: float = 5.0


settings = Settings()
