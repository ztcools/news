"""事件热度评分：用于 Trending 排序。

heat = 重要度(AI 给出) × 权重
     + 来源数量(多源印证越热) × 权重
     + 新鲜度(时间衰减) × 权重
"""
from __future__ import annotations

import math
from datetime import datetime, timezone


def compute_heat(
    *,
    importance: int,
    source_count: int,
    last_activity_at: datetime,
    now: datetime | None = None,
) -> float:
    now = now or datetime.now(timezone.utc)
    if last_activity_at.tzinfo is None:
        last_activity_at = last_activity_at.replace(tzinfo=timezone.utc)

    age_hours = max((now - last_activity_at).total_seconds() / 3600.0, 0.0)
    # 半衰期约 48 小时的指数衰减
    freshness = math.exp(-age_hours / 48.0)

    # 多源印证：对数增益，避免单源刷屏
    corroboration = math.log2(source_count + 1)

    return round(
        importance * 1.0 + corroboration * 15.0 + freshness * 40.0, 4
    )
