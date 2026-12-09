from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    bedrock_region: str = "ap-northeast-2"
    bedrock_model_id: str = ""  # boto3 is installed; Bedrock calls are not implemented yet


settings = Settings()
