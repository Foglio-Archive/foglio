from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationInfo, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Only these environments may use the mock mailer, a generated OTP secret or non-Secure cookies.
LOCAL_ENVS = frozenset({"development", "test"})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str = "sqlite:///./foglio.db"
    # Browser-facing origin; the only Origin accepted for state-changing requests (CSRF).
    public_base_url: str = "http://localhost:3000"
    tmdb_api_token: SecretStr = SecretStr("")
    # TMDB calls (03 §11): per-request timeout and max concurrent upstream calls.
    tmdb_timeout_seconds: float = 5.0
    tmdb_max_concurrency: int = 8

    otp_hmac_secret: SecretStr = SecretStr("")
    mail_provider: str = ""  # "ses" | "mock"; empty means mock in development/test
    ses_region: str = "ap-northeast-2"
    ses_from_email: str = ""
    # Dev-only mailbox for the mock sender (one file per message); never used with SES.
    mock_mail_dir: str = ""
    # Take the client IP from the right-most X-Forwarded-For entry (set only behind the frontend).
    trust_forwarded_for: bool = False

    # Request limits: count per window (seconds). Rationale: docs/evidence/FGL-04-B.md.
    login_limit: int = 5
    login_window: int = 60
    login_ip_limit: int = 20
    otp_send_email_limit: int = 5
    otp_send_ip_limit: int = 20
    otp_send_window: int = 3600
    otp_verify_email_limit: int = 10
    otp_verify_ip_limit: int = 30
    otp_verify_window: int = 600
    # Extra BEGIN IMMEDIATE attempts after busy_timeout (5 s) runs out, then 503 DB_BUSY.
    db_busy_retries: int = 2

    # Release notifications (FGL-11), in-process daily batch: docs/evidence/FGL-11-B.md.
    # Compose passes the same names to the Web container (compose.yaml). Bad values stop startup.
    notification_scheduler_enabled: bool = True
    notification_run_hour_kst: int = Field(9, ge=0, le=23)  # 03 §10: once a day at 09:00 KST
    notification_check_seconds: int = Field(300, ge=1)  # how often the scheduler checks
    notification_retry_seconds: int = Field(1800, ge=1)  # wait after a failed or partial run
    notification_lease_seconds: int = Field(600, ge=60)  # renewed before every lookup chunk
    notification_max_lookups: int = Field(3000, ge=1)  # TMDB lookups per phase per run
    notification_workers: int = Field(4, ge=1)  # concurrent lookups, <= tmdb_max_concurrency
    # Service tokens for /internal (03 §11.1); empty = that caller is refused. Same variable
    # names as the callers' settings so one value is injected on both sides.
    ai_web_internal_token: SecretStr = SecretStr("")
    game_web_internal_token: SecretStr = SecretStr("")

    @property
    def is_local(self) -> bool:
        return self.app_env in LOCAL_ENVS

    @property
    def cookie_secure(self) -> bool:
        # Secure=false only for an explicit local HTTP setup.
        return not (self.is_local and urlsplit(self.public_base_url).scheme == "http")

    @property
    def effective_mail_provider(self) -> str:
        return self.mail_provider or ("mock" if self.is_local else "")

    @field_validator("notification_workers")
    @classmethod
    def _workers_within_tmdb_slots(cls, value: int, info: ValidationInfo) -> int:
        # Field-level so the error shows only this value, never the other (secret) settings.
        if value > info.data.get("tmdb_max_concurrency", value):
            raise ValueError("must not exceed TMDB_MAX_CONCURRENCY")
        return value

    @model_validator(mode="after")
    def _guard_non_local(self) -> "Settings":
        if self.mail_provider not in ("", "ses", "mock"):
            raise ValueError("MAIL_PROVIDER must be 'ses' or 'mock'")
        if self.is_local:
            return self
        if self.mail_provider != "ses":
            raise ValueError("MAIL_PROVIDER must be 'ses' outside development/test")
        if not self.ses_from_email:
            raise ValueError("SES_FROM_EMAIL is required outside development/test")
        if len(self.otp_hmac_secret.get_secret_value()) < 32:
            raise ValueError("OTP_HMAC_SECRET (>= 32 chars) is required outside development/test")
        return self


settings = Settings()
