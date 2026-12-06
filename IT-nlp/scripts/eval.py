"""独立评测集与越界负样本的评测脚本。

口径说明：
主集 corpus.csv 在调词时用过，只能看趋势，不作为对外指标；
test20.csv 由人工标注、未参与任何调词，对外报的准确率以它为准；
negative20.csv 只看意图，判成 I01 至 I05 的任一个都算误接，紧急度不参与统计。

脚本只做“预测与标签比对”，不读主集、不改词表，
避免拿同一批语料既训练又考试。
"""

import argparse
import csv
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.intent import classify  # noqa: E402
from app.urgency import decide  # noqa: E402

DEFAULT_SET = "test20c.csv"
TEST_PATH = ROOT / "corpus" / DEFAULT_SET
NEG_PATH = ROOT / "corpus" / "negative20.csv"
REPORT_PATH = ROOT / "corpus" / "eval_report.json"
META_PATH = ROOT / "app" / "eval.json"


def read_rows(path: Path) -> list:
    """读 csv，标签列允许为空；空行的文本直接跳过。"""
    with open(path, encoding="utf-8-sig", newline="") as fp:
        rows = [row for row in csv.DictReader(fp) if (row.get("text") or "").strip()]
    return rows


def evaluate_test_set(path: Path = TEST_PATH) -> dict:
    """逐条比对独立评测集，返回准确率、混淆情况与错例清单。"""
    rows = read_rows(path)

    intent_hit = 0
    urgency_hit = 0
    both_hit = 0
    wrong = []
    # 混淆矩阵按真实意图分行，记录每条被预测成什么，方便看错在哪个方向
    matrix = {}

    for row in rows:
        text = row["text"].strip()
        want_intent = row["intent"].strip()
        want_urgency = row["urgency"].strip()

        got = classify(text)
        judged = decide(text)
        got_intent = got["intent"]
        got_urgency = judged["urgency"]

        intent_hit += got_intent == want_intent
        urgency_hit += got_urgency == want_urgency
        both_hit += (got_intent == want_intent and got_urgency == want_urgency)

        matrix.setdefault(want_intent, {})
        matrix[want_intent][got_intent] = matrix[want_intent].get(got_intent, 0) + 1

        if got_intent != want_intent or got_urgency != want_urgency:
            wrong.append({
                "text": text,
                "want": f"{want_intent}/{want_urgency}",
                "got": f"{got_intent}/{got_urgency}",
                "keywords": judged["keywords"],
            })

    total = len(rows)
    return {
        "set_size": total,
        "intent_accuracy": round(intent_hit / total, 4),
        "urgency_accuracy": round(urgency_hit / total, 4),
        "both_accuracy": round(both_hit / total, 4),
        "matrix": matrix,
        "wrong": wrong,
    }


def evaluate_negative_set() -> dict:
    """越界负样本只看意图：任何 I01 至 I05 都算误接，UNKNOWN 才算拒绝成功。"""
    rows = read_rows(NEG_PATH)
    accepted = []
    for row in rows:
        text = row["text"].strip()
        got = classify(text)["intent"]
        if got != "UNKNOWN":
            accepted.append({"text": text, "got": got})

    total = len(rows)
    return {
        "set_size": total,
        "false_accept": len(accepted),
        "reject_rate": round((total - len(accepted)) / total, 4),
        "accepted": accepted,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="独立评测集与越界负样本评测")
    parser.add_argument("--set", default=DEFAULT_SET, help="corpus 目录下的评测集文件名")
    args = parser.parse_args()

    test_path = ROOT / "corpus" / args.set
    test = evaluate_test_set(test_path)
    negative = evaluate_negative_set()
    generated = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")

    report = {
        "generated_at": generated,
        "set": args.set,
        "test20": {k: v for k, v in test.items() if k != "matrix"},
        "intent_matrix": test["matrix"],
        "negative20": negative,
    }

    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    # meta 接口只需要契约 4.2 约定的三个字段，其余明细留在 eval_report.json
    META_PATH.write_text(json.dumps({
        "set_size": test["set_size"],
        "intent_accuracy": test["intent_accuracy"],
        "urgency_accuracy": test["urgency_accuracy"],
        "evaluated_at": generated,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"独立评测集 {test['set_size']} 条")
    print(f"  意图准确率   {test['intent_accuracy']:.1%}")
    print(f"  紧急度准确率 {test['urgency_accuracy']:.1%}")
    print(f"  两项同时正确 {test['both_accuracy']:.1%}")
    print("  意图混淆（真实 -> 预测）")
    for want, got in test["matrix"].items():
        print(f"    {want}: {got}")
    print("  错例：")
    for item in test["wrong"]:
        print(f"    {item['text']} | 标 {item['want']} 实际 {item['got']} | 命中 {item['keywords']}")

    print(f"越界负样本 {negative['set_size']} 条")
    print(f"  拒识率 {negative['reject_rate']:.1%}，误接 {negative['false_accept']} 条")
    for item in negative["accepted"]:
        print(f"    误接：{item['text']} -> {item['got']}")


if __name__ == "__main__":
    main()
