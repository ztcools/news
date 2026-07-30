"""SQLAlchemy 2.0 异步引擎与会话。

连接池按 2C4G 场景收紧：postgres 侧 max_connections=60，
API(5+10) + worker(5+10) 最坏 30 条，留足余量给 psql / 备份。
"""

from __future__ import annotations

import contextlib
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings

engine = create_async_engine(
    settings.database_url,
    echo=settings.sql_echo,
    pool_pre_ping=True,       # 防止拿到被 postgres 单方面关闭的死连接
    pool_size=5,
    max_overflow=10,
    pool_recycle=1800,
    pool_timeout=30,
    connect_args={
        # asyncpg 的语句缓存与 pgbouncer/连接复用容易打架，且本站 SQL 形态多变，
        # 收益有限，直接关掉换取稳定性。
        "statement_cache_size": 0,
        "server_settings": {"application_name": "frontier"},
    },
)

SessionFactory = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


class Base(DeclarativeBase):
    """所有 ORM 模型的声明式基类（Alembic 依此收集元数据）。"""


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI 依赖：请求级会话。

    路由内显式 commit；异常时由 async with 自动 rollback。
    """
    async with SessionFactory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


@contextlib.asynccontextmanager
async def session_scope() -> AsyncGenerator[AsyncSession, None]:
    """脱离请求上下文使用（流水线 / 定时任务）：成功自动提交，失败自动回滚。"""
    async with SessionFactory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def dispose_engine() -> None:
    await engine.dispose()
