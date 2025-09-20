from functools import lru_cache
from pydantic import AnyUrl, Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_name: str = Field(default="Scalable URL Shortener")
    api_prefix: str = Field(default="/api/v1")
    database_url: AnyUrl = Field(
        default="postgresql+asyncpg://postgres:postgres@postgres:5432/url_shortener"
    )
    redis_url: AnyUrl = Field(default="redis://redis:6379/0")
    base_url: AnyUrl = Field(default="http://localhost:8000")

    cache_ttl_seconds: int = Field(default=3600, ge=1)
    rate_limit_requests: int = Field(default=1000, ge=1)
    rate_limit_window_seconds: int = Field(default=60, ge=1)
    short_code_length: int = Field(default=8, ge=4)
    max_url_length: int = Field(default=2048, ge=1)

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache
def get_settings() -> Settings:
    return Settings()
