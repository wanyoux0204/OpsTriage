"""人工修正样本的回流（概要设计 3.3「两类修正一并进入样本池，按周回流再训练」）。

工单详情页允许处理人改选类别、管理员批量复核，"识别待确认"工单也可能被报修人改选。
这些修正样本都是真实域数据，比合成数据值钱，必须留档而不是只写一个标记字段。
本模块把回传的图片落到 dataset/feedback/<修正后类别>/ 下，并在
dataset/feedback/feedback_index.csv 追加一行索引（图片路径、原判定、修正后类别、备注）。

设计要点：
- 只接受 8 个细标签作为修正结果，其余一律拒绝，防止把脏标签喂进训练集；
- 文件按"类别 + 时间 + 随机串"命名，同名不覆盖；
- 索引只追加不修改，便于回溯"这条样本是谁在什么时候回传的"；
- 写盘放在 dataset/ 下（已被 .gitignore 排除中间产物，图片本体按交付要求单独打包）。
"""

from __future__ import annotations

import csv
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

from app.config import BASE_DIR, settings
from app.labels import LABELS

_LOCK = threading.Lock()
_HEADER = ["sample_id", "file", "corrected_label", "top1_label", "confidence", "note", "ticket_no", "create_time"]


def _ext(raw: bytes) -> str:
    return ".png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else ".jpg"


def index_path() -> Path:
    return settings.feedback_abs_dir / "feedback_index.csv"


def _display_path(path: Path) -> str:
    """库内索引尽量存相对项目根的路径；目录被配置到项目外时退回绝对路径。"""
    try:
        return path.relative_to(BASE_DIR).as_posix()
    except ValueError:
        return path.as_posix()


def save_sample(
    raw: bytes,
    corrected_label: str,
    *,
    predicted: Optional[Dict[str, Any]] = None,
    note: str = "",
    ticket_no: str = "",
) -> Dict[str, Any]:
    """保存一条修正样本，返回可回传给调用方的信息。"""
    label = corrected_label.strip().upper()
    if label not in LABELS:
        raise ValueError(f"未知类别 {corrected_label}，只能是 {', '.join(LABELS)}")

    root = settings.feedback_abs_dir
    target_dir = root / label
    target_dir.mkdir(parents=True, exist_ok=True)

    now = time.localtime()
    stamp = time.strftime("%Y%m%d%H%M%S", now)
    sample_id = f"fb{stamp}{uuid.uuid4().hex[:4]}"
    filename = f"{label.lower()}_{sample_id}{_ext(raw)}"
    file_path = target_dir / filename

    with _LOCK:
        file_path.write_bytes(raw)
        row = {
            "sample_id": sample_id,
            "file": _display_path(file_path),
            "corrected_label": label,
            "top1_label": (predicted or {}).get("label", ""),
            "confidence": (predicted or {}).get("confidence", ""),
            "note": (note or "")[:200],
            "ticket_no": (ticket_no or "")[:32],
            "create_time": time.strftime("%Y-%m-%dT%H:%M:%S", now),
        }
        idx = index_path()
        is_new = not idx.exists()
        with idx.open("a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=_HEADER)
            if is_new:
                writer.writeheader()
            writer.writerow(row)

    return {
        "sampleId": sample_id,
        "correctedLabel": label,
        "savedPath": row["file"],
        "indexFile": _display_path(idx),
        "original": {"label": row["top1_label"], "confidence": row["confidence"]},
        "createTime": row["create_time"],
    }


def library_size() -> int:
    """样本池里已有的图片总数，供健康检查/汇报使用。"""
    root = settings.feedback_abs_dir
    if not root.exists():
        return 0
    return sum(1 for p in root.rglob("*") if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
