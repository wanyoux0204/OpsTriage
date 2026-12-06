"""识别链路的运行指标采集（概要设计 3.3 的四项指标）。

概要设计要求"识别链路按日采集四项指标"：P95 响应时延、降级率、低置信占比、
人工改选率。前三项本服务自己就能算，第四项由调用方把人工改选的反馈样本回传后累计。
本模块用一个固定长度的滑动窗口保存最近若干次预测记录，按需聚合，不落盘、不依赖
外部监控组件，保证服务在没有 Prometheus 的环境下也能被 curl 查到现状。

设计取舍：
- 只保留最近 N 条记录（默认 1000），避免长时间运行内存增长；
- 线程安全：uvicorn 可能用多线程跑同步接口，写入与快照都加锁；
- 指标口径写进 docstring，避免答辩时"数字对不上"。
"""

from __future__ import annotations

import threading
import time
from collections import Counter, deque
from typing import Any, Deque, Dict, Optional


class MetricsCollector:
    """最近 N 次预测的滑动窗口统计。"""

    def __init__(self, window: int = 1000) -> None:
        self._window = max(10, int(window))
        self._rows: Deque[Dict[str, Any]] = deque(maxlen=self._window)
        self._lock = threading.Lock()
        # 人工改选计数：调用方通过反馈接口回传，用于计算"人工改选率"
        self._feedback_total = 0
        self._feedback_corrected = 0
        self._feedback_labels: Counter[str] = Counter()

    # ---------------------------------------------------------------- 写入
    def record(
        self,
        *,
        ok: bool,
        cost_ms: int,
        degraded: bool = False,
        label: Optional[str] = None,
        confidence: Optional[float] = None,
        decision: Optional[str] = None,
        need_confirm: Optional[bool] = None,
        is_nonfault: Optional[bool] = None,
    ) -> None:
        row = {
            "ts": time.time(),
            "ok": bool(ok),
            "cost_ms": int(cost_ms),
            "degraded": bool(degraded),
            "label": label,
            "confidence": confidence,
            "decision": decision,
            "need_confirm": need_confirm,
            "is_nonfault": is_nonfault,
        }
        with self._lock:
            self._rows.append(row)

    def record_feedback(self, corrected: bool, label: str) -> None:
        """调用方回传一条人工修正样本：corrected=True 表示用户改选了类别。"""
        with self._lock:
            self._feedback_total += 1
            if corrected:
                self._feedback_corrected += 1
                self._feedback_labels[label] += 1

    # ---------------------------------------------------------------- 读取
    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            rows = list(self._rows)
            fb_total = self._feedback_total
            fb_corrected = self._feedback_corrected
            fb_labels = dict(self._feedback_labels)

        requests = len(rows)
        if requests == 0:
            return {
                "window_size": self._window,
                "requests": 0,
                "success": 0,
                "failed": 0,
                "success_rate": 0.0,
                "latency_ms": {"avg": 0.0, "p50": 0.0, "p95": 0.0, "max": 0.0},
                "degrade_rate": 0.0,
                "low_confidence_rate": 0.0,
                "nonfault_rate": 0.0,
                "avg_confidence": 0.0,
                "feedback_total": fb_total,
                "feedback_corrected": fb_corrected,
                "manual_correct_rate": round(fb_corrected / fb_total, 4) if fb_total else None,
                "corrected_labels": fb_labels,
                "by_label": {},
                "targets": _TARGETS,
                "message": "窗口内暂无预测请求",
            }

        ok_rows = [r for r in rows if r["ok"]]
        fail_rows = [r for r in rows if not r["ok"]]
        costs = sorted(r["cost_ms"] for r in ok_rows) or [0]

        def pct(p: float) -> float:
            # 与 tools/benchmark.py 同一口径，保证文档里的数字能对上
            idx = min(len(costs) - 1, int(round(p / 100 * (len(costs) - 1))))
            return float(costs[idx])

        low_conf = sum(1 for r in ok_rows if r["need_confirm"])
        nonfault = sum(1 for r in ok_rows if r["is_nonfault"])
        degraded = sum(1 for r in rows if r["degraded"])
        labels = Counter(r["label"] for r in ok_rows if r["label"])

        corrected_rate = (fb_corrected / fb_total) if fb_total else None
        return {
            "window_size": self._window,
            "requests": requests,
            "success": len(ok_rows),
            "failed": len(fail_rows),
            "success_rate": round(len(ok_rows) / requests, 4),
            # ① 响应时延：纯推理耗时，不含网络与上传
            "latency_ms": {
                "avg": round(sum(costs) / len(costs), 1),
                "p50": pct(50),
                "p95": pct(95),
                "max": float(costs[-1]),
            },
            # ② 降级率：模型不可用 / 推理异常导致的 2001
            "degrade_rate": round(degraded / requests, 4),
            # ③ 低置信占比：need_confirm=True（置信度低于阈值）
            "low_confidence_rate": round(low_conf / len(ok_rows), 4) if ok_rows else 0.0,
            "nonfault_rate": round(nonfault / len(ok_rows), 4) if ok_rows else 0.0,
            "avg_confidence": round(
                sum(r["confidence"] for r in ok_rows if r["confidence"] is not None) / len(ok_rows), 4
            ) if ok_rows else 0.0,
            # ④ 人工改选率：反馈样本中用户改选类别的比例
            "feedback_total": fb_total,
            "feedback_corrected": fb_corrected,
            "manual_correct_rate": round(corrected_rate, 4) if corrected_rate is not None else None,
            "corrected_labels": fb_labels,
            "by_label": dict(labels),
            "targets": _TARGETS,
        }

    def reset(self) -> None:
        with self._lock:
            self._rows.clear()
            self._feedback_total = 0
            self._feedback_corrected = 0
            self._feedback_labels.clear()


# 设计值的验收线（概要设计 3.3），随指标一起返回，便于前端/运维直接对比
_TARGETS = {
    "p95_latency_ms": 800,
    "degrade_rate": 0.02,
    "low_confidence_rate": 0.15,
    "manual_correct_rate": 0.08,
}
