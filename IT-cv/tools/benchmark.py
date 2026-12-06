"""CV 服务性能基准：串行请求 N 次，统计成功率与响应耗时。

对应实训指导书 9.5 / 11.3 的性能指标（平均值、P95、错误率）。
不依赖 JMeter，没有图形界面的环境也能跑。

用法（先启动服务）：
    python tools/benchmark.py --n 50
    python tools/benchmark.py --n 100 --img dataset/raw/NETWORK/network_0001.jpg
"""

from __future__ import annotations

import argparse
import glob
import json
import statistics
import time
from pathlib import Path

import httpx


def main() -> None:
    parser = argparse.ArgumentParser(description="CV 接口性能基准")
    parser.add_argument("--url", default="http://127.0.0.1:8001/api/cv/predict")
    parser.add_argument("--n", type=int, default=50)
    parser.add_argument("--img", default="", help="缺省时自动取数据集第一张")
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--out", default="docs/benchmark_result.json")
    args = parser.parse_args()

    img = args.img
    if not img:
        cands = sorted(glob.glob("dataset/raw/*/*.jpg"))
        if not cands:
            raise SystemExit("没有可用的测试图片")
        img = cands[0]
    img_path = Path(img)
    print(f"测试图片: {img}  请求次数: {args.n}（预热 {args.warmup} 次）")

    # 用长连接复测：浏览器、Postman、JMeter 默认都复用连接，
    # 每次新建 TCP 会把 Windows 回环的连接建立耗时算进来（实测相差 6 倍）。
    client = httpx.Client(timeout=20)

    def once():
        with img_path.open("rb") as f:
            t0 = time.perf_counter()
            r = client.post(args.url, files={"file": f})
            cost = (time.perf_counter() - t0) * 1000
        ok = r.status_code == 200 and r.json().get("code") == 0
        return ok, cost, r.json()

    for _ in range(args.warmup):
        once()

    costs, ok_count, fails, infer_ms = [], 0, [], []
    for i in range(args.n):
        ok, cost, body = once()
        costs.append(cost)
        if ok:
            ok_count += 1
            infer_ms.append(body["data"]["cost_ms"])
        else:
            fails.append({"index": i + 1, "body": body})
        if (i + 1) % 10 == 0:
            print(f"  {i + 1}/{args.n} ...")

    client.close()

    costs_sorted = sorted(costs)
    def pct(p):
        return costs_sorted[min(len(costs_sorted) - 1, int(round(p / 100 * (len(costs_sorted) - 1))))]

    result = {
        "requests": args.n,
        "success": ok_count,
        "success_rate": round(ok_count / args.n, 4),
        "error_rate": round(1 - ok_count / args.n, 4),
        "avg_ms": round(statistics.mean(costs), 1),
        "p50_ms": round(statistics.median(costs), 1),
        "p90_ms": round(pct(90), 1),
        "p95_ms": round(pct(95), 1),
        "max_ms": round(max(costs), 1),
        "model_infer_avg_ms": round(statistics.mean(infer_ms), 1) if infer_ms else 0,
        "image": img,
        "fail_samples": fails[:3],
    }
    print("\n===== 结果 =====")
    for k, v in result.items():
        if k != "fail_samples":
            print(f"  {k}: {v}")
    if fails:
        print(f"  失败样例: {fails[:2]}")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"结果已写入 {out}")


if __name__ == "__main__":
    main()
