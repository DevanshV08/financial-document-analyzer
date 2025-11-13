from __future__ import annotations
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    APP_ENV: str = "dev"
    LOG_LEVEL: str = "INFO"

    # inside Settings(BaseSettings)
    OPENAI_API_KEY: str | None = None
    LLM_MODEL: str = "gpt-4o-mini"


    DB_URL: str
    REDIS_URL: str

    JWT_SECRET: str
    JWT_EXPIRES_MIN: int = 60

    STORAGE_DIR: str = "./data/quarantine"
    MAX_UPLOAD_MB: int = 25

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()  # load once at import
