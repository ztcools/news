"""基础设施级配置（只读环境变量）。

刻意保持很薄：这里只放「重启才能改」的东西——数据库、密钥、端口。
所有业务配置（LLM 网关、采集阈值、每日上限、提示词……）都在
`settings` 表里，由后台界面维护，见 app/services/settings.py。

这条边界很重要：运维配置进 .env，产品配置进数据库。
"""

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

    # ---------------------------------------------------------------- 运行环境
    app_env: str = Field(default="development")  # development | production
    log_level: str = Field(default="INFO")
    sql_echo: bool = Field(default=False)

    # ---------------------------------------------------------------- 存储
    database_url: str = Field(
        default="postgresql+asyncpg://frontier:frontier@localhost:5432/frontier"
    )
    redis_url: str = Field(default="redis://localhost:6379/0")

    # ---------------------------------------------------------------- 安全
    # 同时用于 JWT 签名与数据库中第三方 API Key 的对称加密，务必足够随机。
    secret_key: str = Field(default="dev-only-insecure-secret-key-change-me-32c")
    access_token_ttl_minutes: int = Field(default=60 * 2)
    refresh_token_ttl_days: int = Field(default=30)
    cookie_secure: bool = Field(default=False)
    cookie_domain: str | None = Field(default=None)

    # 初始超级管理员（幂等创建，已存在则跳过）
    admin_username: str = Field(default="admin")
    admin_password: str = Field(default="")

    # ---------------------------------------------------------------- 站点
    public_base_url: str = Field(default="http://localhost")
    site_name: str = Field(default="Frontier")
    cors_origins: str = Field(default="http://localhost,http://localhost:3000")

    # ---------------------------------------------------------------- 媒体
    media_root: str = Field(default="./data/media")
    # 图片代理单张最大回源体积，超过直接放弃（防止被大图拖垮 500Mbps 出口）
    media_max_bytes: int = Field(default=8 * 1024 * 1024)

    # ---------------------------------------------------------------- 调度
    run_scheduler: bool = Field(default=False)
    scheduler_autostart: bool = Field(default=True)

    # ------------------------------------------- 可选：首启动注入的默认 LLM 网关
    # 留空则平台以「仅采集、不合成」的降级模式启动，等后台配置完成后自动恢复。
    bootstrap_llm_kind: str = Field(default="")
    bootstrap_llm_base_url: str = Field(default="")
    bootstrap_llm_api_key: str = Field(default="")
    bootstrap_llm_triage_model: str = Field(default="")
    bootstrap_llm_writer_model: str = Field(default="")

    # ---------------------------------------------------------------- 派生属性
    @property
    def is_production(self) -> bool:
        return self.app_env.lower() in {"production", "prod"}

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @field_validator("database_url")
    @classmethod
    def _force_async_driver(cls, v: str) -> str:
        """统一收敛到 asyncpg 驱动，避免 .env 写成同步串导致启动即失败。"""
        if v.startswith("postgresql://"):
            return v.replace("postgresql://", "postgresql+asyncpg://", 1)
        return v

    @field_validator("secret_key")
    @classmethod
    def _validate_secret_length(cls, v: str) -> str:
        if len(v) < 32:
            raise ValueError("SECRET_KEY 至少需要 32 个字符：openssl rand -hex 32")
        return v


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
