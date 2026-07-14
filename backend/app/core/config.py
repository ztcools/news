"""全局配置：从环境变量 / .env 读取，集中管理。"""
from __future__ import annotations

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- 数据库 / 缓存 ----
    database_url: str = Field(
        default="postgresql+asyncpg://aiintel:aiintel@localhost:5432/aiintel"
    )
    redis_url: str = Field(default="redis://localhost:6379/0")

    # ---- LLM ----
    # mock | anthropic | openai | zhipu
    llm_provider: str = Field(default="mock")
    anthropic_api_key: str = Field(default="")
    anthropic_model: str = Field(default="claude-opus-4-8")
    openai_api_key: str = Field(default="")
    openai_model: str = Field(default="gpt-4o")
    zhipu_api_key: str = Field(default="")
    zhipu_model: str = Field(default="glm-4-flash")
    zhipu_api_base: str = Field(default="https://open.bigmodel.cn/api/paas/v4")

    # ---- 数据源凭证 ----
    github_token: str = Field(default="")

    # ---- Ingestion / Event Engine ----
    ingestion_interval_seconds: int = Field(default=1800)
    event_aggregation_window_hours: int = Field(default=72)
    event_title_similarity_threshold: int = Field(default=82)

    # ---- 后端 ----
    backend_cors_origins: str = Field(default="http://localhost:3000")
    log_level: str = Field(default="INFO")

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.backend_cors_origins.split(",") if o.strip()]

    @field_validator("database_url")
    @classmethod
    def _ensure_async_driver(cls, v: str) -> str:
        # 保证使用 asyncpg 异步驱动
        if v.startswith("postgresql://"):
            return v.replace("postgresql://", "postgresql+asyncpg://", 1)
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
