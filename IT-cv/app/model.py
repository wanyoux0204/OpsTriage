"""ONNX Runtime 推理封装：会话管理、softmax、Top-3 与采信判定。

设计要点：
1. 模型与元信息（类别、阈值、指标）一起加载，避免“权重换了但类别顺序没换”的事故；
2. 会话在进程启动时创建并做一次预热推理，保证第一个真实请求不吃冷启动的耗时；
3. 模型缺失或损坏不阻塞服务启动，健康检查报 down、预测返回 2001，便于运维定位；
4. 采信判定按概要设计表 4 的四个分支输出 decision，调用方不再自己算阈值。
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Dict, List, Optional

import numpy as np
import onnxruntime as ort

from app.config import settings
from app.labels import (
    DECISION_AUTO,
    DECISION_CONFIRM,
    DECISION_NON_FAULT,
    LABELS as DEFAULT_LABELS,
    LABEL_TO_MAJOR,
    LABEL_ZH,
    NON_FAULT_LABEL,
    REVIEW_LOW_CONFIDENCE,
    REVIEW_NONE,
    dept_of_major,
    major_of,
    zh_of,
)

logger = logging.getLogger(__name__)


def _load_meta() -> Dict[str, Any]:
    path = settings.model_meta_abs_path
    if not path.exists():
        logger.warning("模型元信息不存在: %s，使用内置类别表", path)
        return {}
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:  # noqa: BLE001
        logger.warning("模型元信息读取失败: %s", exc)
        return {}


META: Dict[str, Any] = _load_meta()

# 类别顺序以元信息为准，元信息缺失时回落到代码内置顺序
LABELS: List[str] = list(META.get("labels") or DEFAULT_LABELS)
LABEL_ZH_MAP: Dict[str, str] = {**LABEL_ZH, **META.get("label_zh", {})}
LABEL_MAJOR_MAP: Dict[str, str] = {**LABEL_TO_MAJOR, **META.get("label_to_major", {})}
MODEL_VERSION: str = str(META.get("model_version") or settings.model_version)
METRICS: Dict[str, Any] = dict(META.get("metrics") or {})


def _build_session() -> Optional[ort.InferenceSession]:
    model_path = settings.model_abs_path
    if not model_path.exists():
        logger.error("模型文件不存在: %s", model_path)
        return None

    so = ort.SessionOptions()
    so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    so.intra_op_num_threads = max(1, settings.intra_op_threads)
    so.log_severity_level = 3

    available = ort.get_available_providers()
    if settings.use_cuda and "CUDAExecutionProvider" in available:
        wanted = ["CUDAExecutionProvider", "CPUExecutionProvider"]
    else:
        # 显式只用 CPU provider，避免 ORT 反复尝试加载缺失的 CUDA 依赖
        wanted = ["CPUExecutionProvider"]
    try:
        sess = ort.InferenceSession(str(model_path), sess_options=so, providers=wanted)
    except Exception as exc:  # noqa: BLE001
        logger.error("模型加载失败: %s", exc)
        return None
    logger.info("ONNX 会话已就绪 provider=%s", sess.get_providers()[0])
    return sess


_session: Optional[ort.InferenceSession] = _build_session()
_input_name: str = _session.get_inputs()[0].name if _session else "input"
_input_shape: List[int] = list(_session.get_inputs()[0].shape) if _session else []


def _warmup() -> None:
    """预热：让首次真实请求拿到稳定的耗时代价。"""
    if _session is None:
        return
    try:
        dummy = np.zeros((1, 3, 224, 224), dtype=np.float32)
        for _ in range(2):
            _session.run(None, {_input_name: dummy})
        logger.info("模型预热完成")
    except Exception as exc:  # noqa: BLE001
        logger.warning("模型预热失败: %s", exc)


_warmup()


def is_ready() -> bool:
    return _session is not None


def provider_name() -> str:
    if _session is None:
        return "none"
    providers = _session.get_providers()
    return providers[0] if providers else "none"


def runtime_info() -> Dict[str, Any]:
    return {
        "status": "up" if is_ready() else "down",
        "model_version": MODEL_VERSION,
        "provider": provider_name(),
        "input_name": _input_name,
        "input_shape": _input_shape,
        "threshold": settings.confidence_threshold,
        "labels": LABELS,
    }


def _softmax(x: np.ndarray) -> np.ndarray:
    x = x - np.max(x, axis=-1, keepdims=True)
    e = np.exp(x)
    return e / np.sum(e, axis=-1, keepdims=True)


def predict(input_tensor: np.ndarray, topk: int = 3) -> Dict[str, Any]:
    """输入 [1,3,224,224] float32，输出统一字段的预测结果。

    模型不可用时抛 RuntimeError，由接口层转 2001 AI_UNAVAILABLE。
    """
    if _session is None:
        raise RuntimeError("model not loaded")

    start = time.perf_counter()
    logits = _session.run(None, {_input_name: input_tensor})[0]
    probs = _softmax(np.asarray(logits, dtype=np.float64))[0]
    cost_ms = int((time.perf_counter() - start) * 1000)

    order = np.argsort(probs)[::-1]
    k = max(1, min(topk, len(LABELS), probs.shape[0]))
    top3 = []
    for idx in order[:k]:
        label = LABELS[int(idx)]
        top3.append(
            {
                "label": label,
                "label_zh": zh_of(label) if label in LABEL_ZH else LABEL_ZH_MAP.get(label, label),
                "category_major": LABEL_MAJOR_MAP.get(label, major_of(label)),
                "prob": round(float(probs[int(idx)]), 4),
            }
        )

    top1 = top3[0]
    confidence = top1["prob"]
    threshold = float(settings.confidence_threshold)
    is_nonfault = top1["label"] == NON_FAULT_LABEL

    if is_nonfault:
        decision = DECISION_NON_FAULT
        review_status = REVIEW_NONE
        need_confirm = False
    elif confidence < threshold:
        decision = DECISION_CONFIRM
        review_status = REVIEW_LOW_CONFIDENCE
        need_confirm = True
    else:
        decision = DECISION_AUTO
        review_status = REVIEW_NONE
        need_confirm = False

    major = LABEL_MAJOR_MAP.get(top1["label"], major_of(top1["label"]))
    return {
        "label": top1["label"],
        "label_zh": top1["label_zh"],
        "category_major": major,
        "category_major_zh": {"DEVICE": "设备故障", "NETWORK": "网络故障",
                              "ENVIRONMENT": "环境设施", "OTHER": "其他"}.get(major, "其他"),
        "confidence": confidence,
        "threshold": threshold,
        "need_confirm": bool(need_confirm),
        "review_status": review_status,
        "decision": decision,
        "is_nonfault": bool(is_nonfault),
        "suggest_dept": dept_of_major(major),
        "top3": top3,
        "model_version": MODEL_VERSION,
        "cost_ms": cost_ms,
    }
