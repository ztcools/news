"""Alembic 运行环境。

要点：
1. 连接串统一从 app.core.config 读取，不在 alembic.ini 写死凭据。
2. 用 asyncio 引擎 + run_sync 跑迁移，省掉再引入一个同步驱动的依赖。
3. 迁移前取 advisory lock：backend 与 worker 会同时启动，
   没有锁两边会同时 CREATE TABLE 而互相报错。
"""

from __future__ import annotations

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool, text
from sqlalchemy.ext.asyncio import async_engine_from_config

import app.models  # noqa: F401  — 必须 import，Base.metadata 才能收集到全部模型
from app.core.config import settings
from app.core.database import Base

config = context.config
config.set_main_option("sqlalchemy.url", settings.database_url)

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata

# 固定的锁 ID：任何实例跑迁移都要先拿到它
_MIGRATION_LOCK_ID = 8_452_119_003

# 手工 DDL 维护的索引：trigram 索引与部分索引（WHERE 条件）都无法用
# SQLAlchemy 的 Index() 完整表达，因此写在迁移脚本里。必须在此登记，
# 否则每次 autogenerate 都会生成「删掉它们」的迁移。
_MANUAL_INDEX_PREFIXES = ("ix_trgm_",)
_MANUAL_INDEXES = {
    "uq_users_email_lower",
    "ix_story_published_desc",
    "ix_story_hot",
    "ix_story_review_queue",
    "ix_rawitem_pending",
    "ix_rawitem_triaged",
}


def include_object(obj, name, type_, reflected, compare_to) -> bool:
    """把手工维护的索引排除在 autogenerate 比对之外。"""
    if type_ == "index" and name:
        if name in _MANUAL_INDEXES:
            return False
        if name.startswith(_MANUAL_INDEX_PREFIXES):
            return False
    return True


def run_migrations_offline() -> None:
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


def _do_run_migrations(connection) -> None:
    # 事务级 advisory lock：随事务结束自动释放，不需要手动 unlock，
    # 也不会因为进程被 kill 而把锁永久留在库里。
    #
    # 注意：这条 SELECT 会让 SQLAlchemy 自动开启事务（autobegin），
    # 此后 Alembic 的 begin_transaction() 检测到已有外部事务便不再自行提交，
    # 因此必须由调用方在 run_sync 之后显式 commit()，否则 DDL 会被静默回滚。
    connection.execute(text("SELECT pg_advisory_xact_lock(:lock_id)"), {"lock_id": _MIGRATION_LOCK_ID})

    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args={"statement_cache_size": 0},
    )
    async with connectable.connect() as connection:
        await connection.run_sync(_do_run_migrations)
        await connection.commit()  # 见 _do_run_migrations 的说明，缺这行迁移不生效
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
