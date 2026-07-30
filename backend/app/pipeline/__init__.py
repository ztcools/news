"""内容流水线：从原始素材到一篇原创双语解读。

    collect     抓取 + 规则预筛 + 四道去重 → raw_items(stage=new)
    triage      LLM 逐条判断信息增量      → triaged / rejected
    cluster     同一件事的多源归并        → 候选选题（不落库）
    synthesize  双语原创成稿 + 原创度闸门 → stories(review / published)
    runner      编排、互斥、运行留痕

上层只需要认识 runner 里的四个入口：

    from app.pipeline import run_full, run_collect, run_triage, run_synthesize

这里刻意**不**把 `collect` / `triage` / `synthesize` 这三个阶段函数导出到包级别：
它们与同名子模块撞名，一导出就会把子模块属性盖掉，此后
`from app.pipeline import collect` 拿到的是函数而不是模块，
`collect.collect(...)` 报 AttributeError——而且是运行时才报。
需要单个阶段函数就写全路径 `from app.pipeline.collect import collect`。

各阶段之间通过数据库交接（stage 字段），而不是在内存里传对象。
这样任一阶段失败都不会丢掉前面的成果：采集完就落库了，甄别明天再来也行。
唯一的例外是聚类——它的产出是「候选选题」，刻意不落库，
好让后台能预览「今天会写哪几篇」而不产生副作用。
"""

from __future__ import annotations

from app.pipeline.cluster import Cluster, ClusterStats, build_clusters
from app.pipeline.collect import CollectStats
from app.pipeline.prefilter import Verdict, evaluate, score
from app.pipeline.runner import (
    RunReport,
    run_collect,
    run_full,
    run_synthesize,
    run_triage,
)
from app.pipeline.synthesize import SynthesizeStats
from app.pipeline.triage import TriageStats

__all__ = [
    "Cluster",
    "ClusterStats",
    "CollectStats",
    "RunReport",
    "SynthesizeStats",
    "TriageStats",
    "Verdict",
    "build_clusters",
    "evaluate",
    "run_collect",
    "run_full",
    "run_synthesize",
    "run_triage",
    "score",
]
