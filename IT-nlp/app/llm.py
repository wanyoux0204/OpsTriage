"""DeepSeek 调用封装。

只做三件事：发一次对话请求、从回复里抠出 JSON、按枚举校验结果。
网络错误、超时、非 JSON、枚举越界全部折算成 ok=False，
由调用方决定回落兜底，绝不让异常穿透到路由层。

实现用标准库 urllib，不额外装 httpx：
运行环境装依赖需要管理员权限，少一个依赖就少一道部署门槛。
异步接口用 asyncio.to_thread 包住阻塞调用，事件循环不会被 2 秒的等待卡住。
"""

import asyncio
import json
import logging
import socket
import time
import urllib.error
import urllib.request

from app.config import settings
from app.prompts import build_intent_messages, build_urgency_messages

logger = logging.getLogger(__name__)

URGENCY_VALUES = {"HIGH", "MEDIUM", "LOW"}
INTENT_VALUES = {"I01", "I02", "I03", "I04", "I05", "UNKNOWN"}


def _post_json(payload: dict, timeout: float) -> dict:
    """同步发送一次 chat/completions 请求，返回解析后的响应体。"""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        settings.deepseek_base_url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {settings.deepseek_api_key}",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _extract_json(content: str) -> dict:
    """从模型回复里抠 JSON。

    模型偶尔会加 ```json 围栏或前后说明，这里先截取第一个左花括号到最后一个右花括号，
    再交给 json.loads；截不出来就抛 ValueError，让上层按“无法解析”处理。
    """
    if not content:
        raise ValueError("empty content")
    start = content.find("{")
    end = content.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no json object")
    return json.loads(content[start:end + 1])


async def _chat(messages: list, timeout_ms: int) -> dict:
    """发一次对话，返回 ok、content、错误类型与耗时。"""
    if not settings.deepseek_api_key:
        return {"ok": False, "error": "no_key", "latency_ms": 0}

    payload = {
        "model": settings.deepseek_model,
        "messages": messages,
        "temperature": 0,
        "max_tokens": 120,
        "stream": False,
    }
    started = time.perf_counter()
    timeout = max(timeout_ms, 1) / 1000
    try:
        data = await asyncio.to_thread(_post_json, payload, timeout)
    except socket.timeout:
        return {"ok": False, "error": "timeout", "latency_ms": int((time.perf_counter() - started) * 1000)}
    except urllib.error.HTTPError as exc:
        logger.warning("DeepSeek 返回 HTTP %s", exc.code)
        return {"ok": False, "error": f"http_{exc.code}", "latency_ms": int((time.perf_counter() - started) * 1000)}
    except (urllib.error.URLError, OSError) as exc:
        logger.warning("DeepSeek 网络不可达：%s", type(exc).__name__)
        return {"ok": False, "error": "network", "latency_ms": int((time.perf_counter() - started) * 1000)}
    except ValueError:
        return {"ok": False, "error": "bad_response", "latency_ms": int((time.perf_counter() - started) * 1000)}

    latency = int((time.perf_counter() - started) * 1000)
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return {"ok": False, "error": "bad_shape", "latency_ms": latency}
    return {"ok": True, "content": content, "latency_ms": latency}


async def judge_urgency(text: str, scope: str = "UNKNOWN") -> dict:
    """让模型判紧急度，返回结构化结果；任何异常都收敛成 ok=False。"""
    reply = await _chat(build_urgency_messages(text, scope), settings.llm_timeout_ms)
    if not reply["ok"]:
        return reply

    latency = reply["latency_ms"]
    try:
        parsed = _extract_json(reply["content"])
    except ValueError:
        logger.warning("DeepSeek 紧急度回复不是合法 JSON")
        return {"ok": False, "error": "invalid_json", "latency_ms": latency}

    urgency = str(parsed.get("urgency", "")).strip().upper()
    if urgency not in URGENCY_VALUES:
        logger.warning("DeepSeek 返回的紧急度越界：%s", urgency[:20])
        return {"ok": False, "error": "invalid_enum", "latency_ms": latency}

    reason = str(parsed.get("reason", "")).strip() or "规则无法定档，由模型判定"
    return {
        "ok": True,
        "urgency": urgency,
        "reason": reason[:40],
        "latency_ms": latency,
        "model_version": settings.deepseek_model,
    }


async def judge_intent(text: str) -> dict:
    """让模型判意图，当前未接入主链，供意图兜底与 FAQ 场景复用。"""
    reply = await _chat(build_intent_messages(text), settings.llm_timeout_ms)
    if not reply["ok"]:
        return reply

    latency = reply["latency_ms"]
    try:
        parsed = _extract_json(reply["content"])
    except ValueError:
        return {"ok": False, "error": "invalid_json", "latency_ms": latency}

    code = str(parsed.get("intent", "")).strip().upper()
    if code not in INTENT_VALUES:
        return {"ok": False, "error": "invalid_enum", "latency_ms": latency}

    reason = str(parsed.get("reason", "")).strip() or "模型判定"
    return {"ok": True, "intent": code, "reason": reason[:40], "latency_ms": latency}
