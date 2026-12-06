"""运行指标计数器用例。

只验证计数、比率与 P95 口径，不依赖服务进程。
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.metrics import Metrics  # noqa: E402


def test_empty_snapshot():
    """没有请求时全部为零，updated_at 仍要是可读时间。"""
    snapshot = Metrics().snapshot()
    assert snapshot["request_total"] == 0
    assert snapshot["p95_ms"] == 0
    assert snapshot["degrade_rate"] == 0.0
    assert "T" in snapshot["updated_at"]


def test_rates_and_p95():
    """三种来源各记一次，占比均为三分之一，P95 取最大值。"""
    metrics = Metrics()
    metrics.record("RULE", 2)
    metrics.record("MODEL", 1200)
    metrics.record("FALLBACK", 30)

    snapshot = metrics.snapshot()
    assert snapshot["request_total"] == 3
    assert snapshot["rule_hit_rate"] == 0.3333
    assert snapshot["llm_call_rate"] == 0.3333
    assert snapshot["degrade_rate"] == 0.3333
    assert snapshot["p95_ms"] == 1200


def test_p95_window_and_order():
    """P95 按最近窗口排序取位，与输入顺序无关。"""
    metrics = Metrics(window=100)
    for value in range(1, 21):
        metrics.record("RULE", value)

    assert metrics.snapshot()["p95_ms"] == 19
