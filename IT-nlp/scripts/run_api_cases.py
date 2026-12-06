"""执行契约里的十条接口用例，并把每次原始响应落到 docs/test_logs。

脚本只依赖标准库，运行前需要先在本机 8002 端口拉起 NLP 服务。
每条用例都写明期望的业务字段，跑完打印通过情况，方便直接誊进测试记录。
"""

import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

BASE_URL = "http://127.0.0.1:8002"
ROOT = Path(__file__).resolve().parents[1]
LOG_DIR = ROOT / "docs" / "test_logs"

CASES = [
    {
        "case_id": "TC01",
        "title": "打印机卡纸",
        "path": "/api/nlp/urgency",
        "body": {"text": "打印机卡纸了"},
        "expect": {"code": 0, "intent": "I01", "urgency": "MEDIUM"},
    },
    {
        "case_id": "TC02",
        "title": "整栋楼断网",
        "path": "/api/nlp/urgency",
        "body": {"text": "整栋楼都断网了"},
        "expect": {"code": 0, "intent": "I02", "urgency": "HIGH"},
    },
    {
        "case_id": "TC03",
        "title": "插座打火花",
        "path": "/api/nlp/urgency",
        "body": {"text": "插座打火花，整排工位都跳闸了"},
        "expect": {"code": 0, "intent": "I03", "urgency": "HIGH"},
    },
    {
        "case_id": "TC04",
        "title": "咨询处理时长",
        "path": "/api/nlp/intent",
        "body": {"text": "报修后多久能来处理"},
        "expect": {"code": 0, "intent": "I04", "urgency": "LOW"},
    },
    {
        "case_id": "TC05",
        "title": "投诉没人处理",
        "path": "/api/nlp/urgency",
        "body": {"text": "报修三天没人管，太差"},
        "expect": {"code": 0, "intent": "I05", "urgency": "HIGH"},
    },
    {
        "case_id": "TC06",
        "title": "文本过短",
        "path": "/api/nlp/urgency",
        "body": {"text": "坏了"},
        "expect": {"code": 1001},
    },
    {
        "case_id": "TC07",
        "title": "空文本",
        "path": "/api/nlp/urgency",
        "body": {"text": ""},
        "expect": {"code": 1001},
    },
    {
        "case_id": "TC08",
        "title": "越界请求订机票",
        "path": "/api/nlp/intent",
        "body": {"text": "帮我订一张机票"},
        "expect": {"code": 0, "intent": "UNKNOWN"},
    },
    {
        "case_id": "TC09",
        "title": "FAQ 工单进度",
        "path": "/api/nlp/faq",
        "body": {"question": "怎么查看工单进度"},
        "expect": {"code": 0, "hit": False, "kb_source": "NONE"},
    },
    {
        "case_id": "TC10",
        "title": "FAQ 隐私问题",
        "path": "/api/nlp/faq",
        "body": {"question": "你们领导电话多少"},
        "expect": {"code": 0, "hit": False, "kb_source": "NONE"},
    },
]


def post_json(path: str, body: dict) -> tuple:
    """发一条 JSON 请求，业务错误也按正常响应读回来，避免把 1001 当成连接失败。"""
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        BASE_URL + path,
        data=data,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            raw = response.read().decode("utf-8")
            status = response.status
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        status = exc.code
    return status, raw, json.loads(raw)


def compare(case: dict, payload: dict) -> list:
    """逐项比对期望字段，返回不符合的说明；空列表代表这条通过。"""
    data = payload.get("data") or {}
    expect = case["expect"]
    problems = []

    if payload.get("code") != expect["code"]:
        problems.append(f"code 期望 {expect['code']}，实际 {payload.get('code')}")
    for key in ("intent", "urgency", "hit", "kb_source"):
        if key not in expect:
            continue
        actual = data.get(key)
        if actual != expect[key]:
            problems.append(f"{key} 期望 {expect[key]}，实际 {actual}")
    return problems


def main() -> int:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    generated = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
    results = []
    failed = 0

    for case in CASES:
        status, raw, payload = post_json(case["path"], case["body"])
        problems = compare(case, payload)
        passed = not problems
        failed += 0 if passed else 1

        log_name = f"{case['case_id']}.json"
        (LOG_DIR / log_name).write_text(raw, encoding="utf-8")
        results.append({
            "case_id": case["case_id"],
            "title": case["title"],
            "path": case["path"],
            "body": case["body"],
            "expect": case["expect"],
            "http_status": status,
            "code": payload.get("code"),
            "passed": passed,
            "problems": problems,
            "log": log_name,
        })

        state = "PASS" if passed else "FAIL"
        print(f"{case['case_id']} {state} http={status} code={payload.get('code')} {case['title']}")
        for problem in problems:
            print(f"    {problem}")

    summary = {
        "generated_at": generated,
        "base_url": BASE_URL,
        "total": len(CASES),
        "passed": len(CASES) - failed,
        "failed": failed,
        "cases": results,
    }
    (LOG_DIR / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(f"合计 {summary['total']} 条，通过 {summary['passed']} 条，失败 {failed} 条")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
