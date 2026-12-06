"""大模型链路的回归用例。

不打真实网络：用 monkeypatch 替换 _chat，只验证 JSON 抠取、枚举校验与降级分支。
真实连通性放到联调自检里手工执行，避免测试依赖密钥与外网。
"""

import asyncio
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import app.llm as llm  # noqa: E402
import app.main as main  # noqa: E402


def test_extract_json_with_code_fence():
    """模型爱加 ```json 围栏，抠取逻辑要能剥掉。"""
    parsed = llm._extract_json('```json\n{"urgency": "HIGH", "reason": "马上要用"}\n```')
    assert parsed["urgency"] == "HIGH"


def test_urgency_success(monkeypatch):
    """合法回复应返回 MODEL 结果与原因。"""

    async def fake_chat(messages, timeout_ms):
        return {"ok": True, "content": '{"urgency": "high", "reason": "整层受影响"}', "latency_ms": 5}

    monkeypatch.setattr(llm, "_chat", fake_chat)
    result = asyncio.run(llm.judge_urgency("整层楼都上不了网", "ALL"))

    assert result["ok"] is True
    assert result["urgency"] == "HIGH"
    assert result["reason"] == "整层受影响"


def test_urgency_invalid_enum(monkeypatch):
    """枚举越界不能采信，按失败处理交给兜底。"""

    async def fake_chat(messages, timeout_ms):
        return {"ok": True, "content": '{"urgency": "URGENT", "reason": "乱写"}', "latency_ms": 3}

    monkeypatch.setattr(llm, "_chat", fake_chat)
    result = asyncio.run(llm.judge_urgency("打印机卡纸"))

    assert result["ok"] is False
    assert result["error"] == "invalid_enum"


def test_urgency_invalid_json(monkeypatch):
    """回复不是 JSON 时同样不能猜，直接失败。"""

    async def fake_chat(messages, timeout_ms):
        return {"ok": True, "content": "我觉得应该判高", "latency_ms": 3}

    monkeypatch.setattr(llm, "_chat", fake_chat)
    result = asyncio.run(llm.judge_urgency("打印机卡纸"))

    assert result["ok"] is False
    assert result["error"] == "invalid_json"


def test_no_key_skips_network(monkeypatch):
    """密钥为空时直接返回 no_key，不发请求。"""
    monkeypatch.setattr(llm.settings, "deepseek_api_key", "")
    result = asyncio.run(llm.judge_urgency("打印机卡纸"))

    assert result["ok"] is False
    assert result["error"] == "no_key"


def test_assess_model_path(monkeypatch):
    """规则判不出时走模型，源标记为 MODEL，规则编号为 R-LLM。"""

    async def fake_judge(text, scope):
        return {"ok": True, "urgency": "HIGH", "reason": "客户在等", "latency_ms": 40, "model_version": "deepseek-chat"}

    monkeypatch.setattr(main, "judge_urgency", fake_judge)
    data, degraded = asyncio.run(main.assess("今天天气不错", "UNKNOWN"))

    assert degraded is False
    assert data["source"] == "MODEL"
    assert data["urgency"] == "HIGH"
    assert data["basis"]["rule_ids"] == ["R-LLM"]


def test_assess_fallback_path(monkeypatch):
    """模型失败时保持 MEDIUM 兜底，source=FALLBACK，并标记降级。"""

    async def fake_judge(text, scope):
        return {"ok": False, "error": "timeout", "latency_ms": 2000}

    monkeypatch.setattr(main, "judge_urgency", fake_judge)
    data, degraded = asyncio.run(main.assess("今天天气不错", "UNKNOWN"))

    assert degraded is True
    assert data["source"] == "FALLBACK"
    assert data["urgency"] == "MEDIUM"
    assert data["basis"]["rule_ids"] == ["R-DEFAULT"]
    assert "兜底" in data["basis"]["reason"]


def test_assess_rule_path_skips_model(monkeypatch):
    """规则已能定档时不许再调模型，省钱也省时间。"""

    async def fail_if_called(text, scope):
        pytest.fail("规则命中时不应调用模型")

    monkeypatch.setattr(main, "judge_urgency", fail_if_called)
    data, degraded = asyncio.run(main.assess("打印机卡纸了", "UNKNOWN"))

    assert degraded is False
    assert data["source"] == "RULE"
