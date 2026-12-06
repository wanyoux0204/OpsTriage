"""改判回流的落盘与去重用例。

用 tmp_path 隔离，不碰真实的 corpus/feedback.jsonl。
"""

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.feedback import FeedbackStore  # noqa: E402

RECORD = {
    "ticket_id": "TK20261124-0001",
    "text": "打印机卡纸了",
    "original_urgency": "MEDIUM",
    "corrected_urgency": "HIGH",
    "operator_id": 7,
    "reason": "影响出报表",
}


def test_add_and_dedupe(tmp_path):
    """同一工单同一描述只落一条，重复提交返回首次编号。"""
    store = FeedbackStore(tmp_path / "feedback.jsonl")

    accepted, sample_id, total = store.add(RECORD)
    assert accepted is True
    assert total == 1
    assert sample_id.startswith("S")

    accepted_twice, same_id, total_again = store.add(RECORD)
    assert accepted_twice is False
    assert same_id == sample_id
    assert total_again == 1

    changed = dict(RECORD, text="打印机又卡纸了")
    accepted_third, other_id, total_three = store.add(changed)
    assert accepted_third is True
    assert other_id != sample_id
    assert total_three == 2


def test_file_content_and_reload(tmp_path):
    """文件一行一条 JSON；重启后能从文件恢复去重表。"""
    path = tmp_path / "feedback.jsonl"
    store = FeedbackStore(path)
    store.add(RECORD)

    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == 1
    assert lines[0]["ticket_id"] == RECORD["ticket_id"]
    assert lines[0]["corrected_urgency"] == "HIGH"

    reopened = FeedbackStore(path)
    accepted, sample_id, total = reopened.add(RECORD)
    assert accepted is False
    assert sample_id == lines[0]["sample_id"]
    assert total == 1
