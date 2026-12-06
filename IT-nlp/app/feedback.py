"""改判回流落盘。

一行一条 JSON，追加写入 corpus/feedback.jsonl：
工单服务与管理员随时可读，NLP 服务不拿它参与在线判定，
避免“边跑边改”造成同一句话前后判出两个结果。

去重键是 (ticket_id, text)，与契约 4.6 一致：
同一工单同一描述重复提交，返回 accepted=false 和首次生成的 sample_id。
"""

import json
import logging
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

FEEDBACK_PATH = Path(__file__).resolve().parents[1] / "corpus" / "feedback.jsonl"


class FeedbackStore:
    """进程内维护已见键与总数，落盘用追加，重启后从文件恢复。"""

    def __init__(self, path: Path = FEEDBACK_PATH):
        self.path = path
        self._lock = threading.Lock()
        self._loaded = False
        self._seen = {}
        self._total = 0

    def _load(self):
        """首次访问时读一遍已有文件；坏行跳过并记日志，不阻断服务启动。"""
        if self._loaded:
            return
        self._seen = {}
        self._total = 0
        if self.path.exists():
            with open(self.path, encoding="utf-8") as fp:
                for line in fp:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        item = json.loads(line)
                        key = (item.get("ticket_id"), item.get("text"))
                        sample_id = item.get("sample_id")
                    except ValueError:
                        logger.warning("feedback.jsonl 存在无法解析的行，已跳过")
                        continue
                    if key[0] is None or not sample_id:
                        continue
                    self._seen[key] = sample_id
                    self._total += 1
        self._loaded = True

    def add(self, record: dict) -> tuple:
        """写入一条改判样本，返回 accepted、sample_id 与累计条数。"""
        with self._lock:
            self._load()
            key = (record["ticket_id"], record["text"])

            # 重复提交不追加文件，直接回首次的编号，管理员刷新页面不会造出两条样本
            if key in self._seen:
                return False, self._seen[key], self._total

            seq = self._total + 1
            today = datetime.now(timezone(timedelta(hours=8))).strftime("%Y%m%d")
            sample_id = f"S{today}{seq:04d}"

            item = {
                "sample_id": sample_id,
                "ticket_id": record["ticket_id"],
                "text": record["text"],
                "original_urgency": record["original_urgency"],
                "corrected_urgency": record["corrected_urgency"],
                "operator_id": record["operator_id"],
                "reason": record.get("reason") or "",
                "create_time": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
            }

            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8", newline="\n") as fp:
                fp.write(json.dumps(item, ensure_ascii=False) + "\n")

            self._seen[key] = sample_id
            self._total += 1
            return True, sample_id, self._total


STORE = FeedbackStore()
