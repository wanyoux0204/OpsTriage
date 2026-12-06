"""运行指标统计。

进程内计数，服务重启清零，不做持久化，与 CV 服务的 metrics 口径一致。
只统计判定请求（urgency 与 intent 两个路由），FAQ、feedback 不计入，
避免把问答流量混进规则命中率。

P95 取最近 1000 次判定的耗时，样本不足时按实际条数计算；
降级率、模型调用率、规则命中率都是占比，保留四位小数。
"""

import threading
from collections import deque
from datetime import datetime, timedelta, timezone
from math import ceil


class Metrics:
    """线程安全的计数器；FastAPI 的同步路由也会走到这里，所以必须加锁。"""

    def __init__(self, window: int = 1000):
        self._lock = threading.Lock()
        self._durations = deque(maxlen=window)
        self._total = 0
        self._by_source = {"RULE": 0, "MODEL": 0, "FALLBACK": 0}

    def record(self, source: str, cost_ms: int):
        """记一次判定；来源只认契约里的三个值，未知来源按兜底计。"""
        with self._lock:
            self._total += 1
            key = source if source in self._by_source else "FALLBACK"
            self._by_source[key] += 1
            self._durations.append(max(0, int(cost_ms)))

    def _p95(self) -> int:
        if not self._durations:
            return 0
        ordered = sorted(self._durations)
        index = max(0, ceil(len(ordered) * 0.95) - 1)
        return int(ordered[index])

    def snapshot(self) -> dict:
        """按契约 4.7 的字段返回，比率不乘 100，保持 0—1 的小数。"""
        with self._lock:
            total = self._total
            rule = self._by_source["RULE"]
            model = self._by_source["MODEL"]
            fallback = self._by_source["FALLBACK"]
            p95 = self._p95()
            now = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")

        def rate(part: int) -> float:
            return round(part / total, 4) if total else 0.0

        return {
            "request_total": total,
            "p95_ms": p95,
            "degrade_rate": rate(fallback),
            "llm_call_rate": rate(model),
            "rule_hit_rate": rate(rule),
            "updated_at": now,
        }


METRICS = Metrics()
