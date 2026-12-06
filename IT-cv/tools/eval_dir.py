"""目录级批量评估：按类别子目录统计准确率、混淆矩阵与耗时。

用途：
- 评估演示数据或真实采集数据的分类效果；
- 与 train_report.json 的验证集指标对照，识别"同分布虚高"。

用法：
    python tools/eval_dir.py --data-dir dataset/shift_test
    python tools/eval_dir.py --data-dir dataset/raw --limit 10
"""

from __future__ import annotations

import argparse
import glob
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from app import model as cv_model
from app.labels import LABELS
from app.preprocess import decode_image, to_model_input


def main() -> None:
    parser = argparse.ArgumentParser(description="目录级分类评估")
    parser.add_argument("--data-dir", default="dataset/shift_test")
    parser.add_argument("--limit", type=int, default=0, help="每类最多评估 N 张，0 表示全部")
    args = parser.parse_args()

    root = Path(args.data_dir)
    if not root.exists():
        raise SystemExit(f"目录不存在: {root}")
    if not cv_model.is_ready():
        raise SystemExit("模型未加载，请先检查 models/screen_fault.onnx")

    total, correct = 0, 0
    costs = []
    cm = np.zeros((len(LABELS), len(LABELS)), dtype=int)
    errors = []

    for cls in LABELS:
        files = sorted(glob.glob(str(root / cls / "*.jpg")) + glob.glob(str(root / cls / "*.png")))
        if args.limit:
            files = files[: args.limit]
        if not files:
            print(f"[跳过] {cls} 无图片")
            continue
        hit = 0
        for f in files:
            rgb = decode_image(Path(f).read_bytes())
            r = cv_model.predict(to_model_input(rgb))
            costs.append(r["cost_ms"])
            total += 1
            ok = r["label"] == cls
            correct += int(ok)
            hit += int(ok)
            cm[LABELS.index(cls), LABELS.index(r["label"])] += 1
            if not ok:
                errors.append((Path(f).name, cls, r["label"], r["confidence"]))
        print(f"{cls:<14} {hit}/{len(files)} = {hit / len(files):.3f}")

    if not total:
        raise SystemExit("没有可评估的图片")

    print("\n===== 汇总 =====")
    print(f"总体准确率: {correct}/{total} = {correct / total:.4f}")
    if costs:
        print(f"单张耗时: 平均 {np.mean(costs):.1f} ms，P95 {np.percentile(costs, 95):.1f} ms，最大 {max(costs)} ms")

    print("\n混淆矩阵（行=真实，列=预测）")
    header = "".join(f"{c[:6]:>8}" for c in LABELS)
    print(f"{'':<14}{header}")
    for i, cls in enumerate(LABELS):
        row = "".join(f"{cm[i, j]:>8d}" for j in range(len(LABELS)))
        print(f"{cls:<14}{row}")

    if errors:
        print("\n错判明细（前 10 条）")
        for name, true, pred, conf in errors[:10]:
            print(f"  {name:<26} 真实={true:<14} 预测={pred:<14} 置信度={conf:.3f}")
    else:
        print("\n全部判对")


if __name__ == "__main__":
    main()
