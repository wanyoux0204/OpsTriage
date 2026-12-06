"""命令行推理脚本：输入图片，输出类别、置信度与 Top-3。

对应实训指导书 5.7 交付物 3「推理脚本：命令行输入图片路径，输出 Top-3 类别与置信度」。

用法：
    python infer.py --img dataset/raw/NETWORK/network_0001.jpg
    python infer.py --dir dataset/raw/NETWORK --topk 3
    python infer.py --img xx.jpg --json          # 机器可读，便于写进测试记录
"""

from __future__ import annotations

import argparse
import glob
import json
import sys
from pathlib import Path

from app import model as cv_model
from app.preprocess import decode_image, to_model_input


def infer_one(path: str, topk: int = 3) -> dict:
    raw = Path(path).read_bytes()
    rgb = decode_image(raw)
    result = cv_model.predict(to_model_input(rgb), topk=topk)
    result["image_width"] = int(rgb.shape[1])
    result["image_height"] = int(rgb.shape[0])
    return result


def print_human(path: str, r: dict) -> None:
    print(f"\n图片: {path}  ({r['image_width']}×{r['image_height']})")
    print(f"结论: {r['label']} / {r['label_zh']}  →  大类 {r['category_major']}")
    print(f"置信度: {r['confidence']:.4f}   阈值: {r['threshold']:.2f}   "
          f"判定: {r['decision']}   {'建议人工确认' if r['need_confirm'] else '可直接采信'}")
    print(f"建议分派: {r['suggest_dept']}   非故障: {r['is_nonfault']}")
    print("Top-3:")
    for i, c in enumerate(r["top3"], 1):
        print(f"  {i}. {c['label']:<14} {c['label_zh']:<6} {c['prob'] * 100:6.2f}%  ({c['category_major']})")
    print(f"耗时: {r['cost_ms']} ms   模型版本: {r['model_version']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="屏幕故障图像分类命令行推理")
    parser.add_argument("--img", help="单张图片路径")
    parser.add_argument("--dir", help="文件夹，批量推理")
    parser.add_argument("--topk", type=int, default=3)
    parser.add_argument("--json", action="store_true", help="只输出 JSON")
    args = parser.parse_args()

    if not cv_model.is_ready():
        print("模型未加载，请检查 models/screen_fault.onnx 与 models/model_meta.json", file=sys.stderr)
        raise SystemExit(1)

    paths = []
    if args.img:
        paths = [args.img]
    elif args.dir:
        patterns = ("*.jpg", "*.jpeg", "*.png")
        for p in patterns:
            paths.extend(sorted(glob.glob(str(Path(args.dir) / p))))
    if not paths:
        parser.print_help()
        raise SystemExit(2)

    results = []
    for p in paths:
        r = infer_one(p, args.topk)
        results.append({"file": p, **r})
        if not args.json:
            print_human(p, r)

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
