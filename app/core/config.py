"""Application configuration and environment settings."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings with environment variable override support."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    PROJECT_NAME: str = "BuildingPulse"
    VERSION: str = "0.1.0"
    API_V1_STR: str = "/api/v1"
    LOG_LEVEL: str = "INFO"

    # Database configuration: defaults to SQLite for dev, PostgreSQL for Docker/Cloud
    DATABASE_URL: str = "sqlite:///./buildingpulse.db"

    # SQLite connection configuration helper
    SQLITE_CONNECT_ARGS: dict = {"check_same_thread": False}


settings = Settings()
