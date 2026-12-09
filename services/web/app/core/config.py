from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str = "sqlite:///./foglio.db"
    tmdb_api_token: SecretStr = SecretStr("")
    otp_hmac_secret: SecretStr = SecretStr("")
    mail_provider: str = ""


settings = Settings()
