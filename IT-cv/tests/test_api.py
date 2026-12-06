"""接口自动化测试：健康检查、正常预测、格式/大小/损坏校验、统一响应结构。

覆盖实训指导书 11.2 的 TC01—TC07 与 5.7 交付物 4。
运行：python -m pytest -q
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import app

client = TestClient(app)

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
REQUIRED_FIELDS = {
    "label", "label_zh", "category_major", "category_major_zh", "confidence",
    "threshold", "need_confirm", "review_status", "decision", "is_nonfault",
    "suggest_dept", "top3", "model_version", "cost_ms", "image_width", "image_height",
}


def _png_bytes(color=(20, 60, 120), size=(640, 360)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


def _post(payload: bytes, name: str = "screen.png", mime: str = "image/png", headers=None):
    return client.post(
        "/api/cv/predict", files={"file": (name, payload, mime)}, headers=headers or {}
    )


# ------------------------------------------------------------------ 健康检查
def test_health_ok():
    r = client.get("/api/cv/health")
    assert r.status_code == 200
    body = r.json()
    assert body["code"] == 0
    assert body["errCode"] == "SUCCESS"
    assert body["data"]["status"] == "up"
    assert body["data"]["model_version"]
    assert body["requestId"]


def test_request_id_passthrough():
    r = client.get("/api/cv/health", headers={"X-Request-Id": "req-unittest"})
    assert r.json()["requestId"] == "req-unittest"
    assert r.headers["X-Request-Id"] == "req-unittest"


# ------------------------------------------------------------------ 正常预测
def test_predict_ok():
    r = _post(_png_bytes())
    assert r.status_code == 200
    body = r.json()
    assert body["code"] == 0
    data = body["data"]
    assert REQUIRED_FIELDS <= set(data), REQUIRED_FIELDS - set(data)
    assert 0.0 <= data["confidence"] <= 1.0
    assert len(data["top3"]) == 3
    assert abs(sum(c["prob"] for c in data["top3"]) - 1.0) < 0.05
    assert data["category_major"] in {"DEVICE", "NETWORK", "ENVIRONMENT", "OTHER"}
    assert data["review_status"] in {"NONE", "LOW_CONFIDENCE", "CORRECTED"}
    assert data["decision"] in {"AUTO_ACCEPT", "WAIT_CONFIRM", "NON_FAULT", "DEGRADED"}
    assert isinstance(data["cost_ms"], int) and data["cost_ms"] >= 0
    assert data["image_width"] == 640 and data["image_height"] == 360


def test_threshold_logic():
    """非故障走分支 C；其余分支的 need_confirm 必须与置信度/阈值的比较一致。"""
    data = _post(_png_bytes(color=(250, 250, 250))).json()["data"]
    if data["is_nonfault"]:
        assert data["decision"] == "NON_FAULT"
        assert data["need_confirm"] is False
    else:
        assert data["need_confirm"] == (data["confidence"] < data["threshold"])


def test_top3_order_is_desc():
    data = _post(_png_bytes(color=(30, 80, 150))).json()["data"]
    probs = [c["prob"] for c in data["top3"]]
    assert probs == sorted(probs, reverse=True)


# ------------------------------------------------------------------ 异常输入
def test_reject_non_image():
    """TC04：上传 pdf 应返回 1002 FILE_INVALID。"""
    r = _post(b"%PDF-1.4\nfake pdf content", name="a.pdf", mime="application/pdf")
    assert r.status_code == 400
    body = r.json()
    assert body["code"] == 1002
    assert body["errCode"] == "FILE_INVALID"
    assert body["data"] is None
    assert "jpg" in body["message"]


def test_reject_oversize():
    """TC03：超过 5MB 应返回 1002。"""
    payload = PNG_MAGIC + b"\x00" * (6 * 1024 * 1024)
    r = _post(payload, name="big.png")
    assert r.status_code == 400
    assert r.json()["code"] == 1002


def test_reject_corrupt_image():
    payload = PNG_MAGIC + b"\x00" * 64
    r = _post(payload, name="corrupt.png")
    assert r.status_code == 400
    assert r.json()["code"] == 1002


def test_reject_empty_file():
    r = _post(b"", name="empty.png")
    assert r.status_code == 400
    assert r.json()["code"] == 1002


# ------------------------------------------------------------------ 元信息
def test_model_info():
    r = client.get("/api/cv/model")
    body = r.json()
    assert body["code"] == 0
    data = body["data"]
    assert len(data["labels"]) == 8
    assert data["label_to_major"]["NETWORK"] == "NETWORK"
    assert 0 < data["threshold"] < 1


def test_root():
    body = client.get("/").json()
    assert "predict" in body
    assert "metrics" in body


# ------------------------------------------------------------------ 运行指标（概要设计 3.3）
def test_metrics_endpoint():
    """预测之后指标应累计，且四项设计目标随响应返回。"""
    _post(_png_bytes(color=(40, 90, 160)))
    body = client.get("/api/cv/metrics").json()
    assert body["code"] == 0
    data = body["data"]
    assert data["requests"] >= 1
    assert data["success"] >= 1
    assert data["latency_ms"]["p95"] >= 0
    assert 0 <= data["low_confidence_rate"] <= 1
    assert data["targets"]["p95_latency_ms"] == 800
    assert data["targets"]["degrade_rate"] == 0.02
    assert data["feedback_samples"] >= 0


# ------------------------------------------------------------------ 样本回流（概要设计 3.3）
def test_feedback_saves_sample(tmp_path, monkeypatch):
    """回传修正样本应落盘，并把原判定一起记下来。"""
    from app.config import settings

    monkeypatch.setattr(settings, "feedback_dir", str(tmp_path))
    r = client.post(
        "/api/cv/feedback",
        files={"file": ("fb.png", _png_bytes(), "image/png")},
        data={"corrected_label": "NETWORK", "note": "真实截图，模型判成了打印机", "ticketNo": "TK202611180001"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["code"] == 0
    data = body["data"]
    assert data["correctedLabel"] == "NETWORK"
    assert data["sampleId"].startswith("fb")
    saved = Path(data["savedPath"])
    if not saved.is_absolute():
        saved = Path(__file__).resolve().parent.parent / saved
    assert saved.exists()
    assert (tmp_path / "feedback_index.csv").exists()


def test_feedback_rejects_unknown_label(tmp_path, monkeypatch):
    """未知类别必须拒绝，避免脏标签进入训练集。"""
    from app.config import settings

    monkeypatch.setattr(settings, "feedback_dir", str(tmp_path))
    r = client.post(
        "/api/cv/feedback",
        files={"file": ("fb.png", _png_bytes(), "image/png")},
        data={"corrected_label": "UNKNOWN"},
    )
    assert r.json()["code"] == 1001
    assert r.json()["errCode"] == "PARAM_INVALID"


def test_feedback_rejects_non_image():
    r = client.post(
        "/api/cv/feedback",
        files={"file": ("a.pdf", b"%PDF-1.4 x", "application/pdf")},
        data={"corrected_label": "OTHER"},
    )
    assert r.status_code == 400
    assert r.json()["code"] == 1002
