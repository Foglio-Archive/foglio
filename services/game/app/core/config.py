from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    public_base_url: str = "http://localhost:3000"
    web_internal_url: str = "http://web:8000"
    ai_internal_url: str = "http://ai:8000"
    game_internal_auth_header: str = "X-Foglio-Game-Token"
    game_web_internal_token: str = ""
    game_ai_internal_token: str = ""


settings = Settings()
