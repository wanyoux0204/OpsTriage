"""把人工修正样本（dataset/feedback）并入训练数据，形成"回流再训练"闭环。

概要设计 3.3 要求"两类修正一并进入样本池，按周回流再训练"。服务端的
`POST /api/cv/feedback` 负责收样本，本脚本负责在再训练前把它们并入 dataset/raw：
- 按修正后的类别放入对应目录，文件名 `<类别小写>_fb_<sampleId>.jpg`；
- 用 MD5 去重，已经存在的样本不重复导入；
- 只拷贝不改原文件，反馈目录保留原始记录便于追溯。

用法：
    python tools/merge_feedback.py --dry-run     # 先看会导入多少条
    python tools/merge_feedback.py
    python tools/merge_feedback.py --out dataset/raw
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import shutil
from collections import Counter
from pathlib import Path

CLASSES = [
    "SYSTEM_CRASH", "APP_ERROR", "NETWORK", "PRINTER",
    "DISK", "ACCOUNT", "HARDWARE", "OTHER",
]


def md5_of(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description="把反馈样本并入训练集")
    parser.add_argument("--feedback", default="dataset/feedback")
    parser.add_argument("--out", default="dataset/raw")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    root = Path(args.feedback)
    index = root / "feedback_index.csv"
    if not index.exists():
        raise SystemExit(f"没有找到反馈索引 {index}，先调用 POST /api/cv/feedback 收集样本")

    with index.open(encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r.get("file")]

    out = Path(args.out)
    seen = {md5_of(p) for cls in CLASSES for p in (out / cls).glob("*") if p.is_file()} if out.exists() else set()
    imported, dup, missing, bad = 0, 0, [], []
    dist = Counter()

    for r in rows:
        src = Path(r["file"])
        if not src.is_absolute() and not src.exists():
            # 索引里存的是相对项目根目录的路径；换工作目录执行时按根目录再试一次
            src = Path(__file__).resolve().parent.parent / src
        if not src.exists():
            missing.append(r["file"])
            continue
        label = (r.get("corrected_label") or "").strip().upper()
        if label not in CLASSES:
            bad.append((r["file"], label))
            continue

        digest = md5_of(src)
        if digest in seen:
            dup += 1
            continue
        seen.add(digest)
        dist[label] += 1
        imported += 1
        if args.dry_run:
            continue
        dst_dir = out / label
        dst_dir.mkdir(parents=True, exist_ok=True)
        suffix = src.suffix.lower() if src.suffix.lower() in {".jpg", ".jpeg", ".png"} else ".jpg"
        dst = dst_dir / f"{label.lower()}_fb_{r.get('sample_id', 'x')}{suffix}"
        shutil.copy2(src, dst)

    print(f"反馈索引 {len(rows)} 条：导入 {imported} 条，重复跳过 {dup} 条，"
          f"文件缺失 {len(missing)} 条，类别非法 {len(bad)} 条")
    for cls, n in dist.items():
        print(f"  {cls:<14} +{n}")
    if missing[:3]:
        print(f"  [缺失] {missing[:3]}")
    if bad[:3]:
        print(f"  [类别非法] {bad[:3]}")
    if args.dry_run:
        print("这是预演（--dry-run），未写入任何文件。")
    else:
        print("导入完成。下一步：\n"
              "  python tools/prepare_images.py\n"
              "  python tools/split_dataset.py\n"
              "  python tools/build_label_index.py\n"
              "  python train.py --epochs 10 --no-cache")


if __name__ == "__main__":
    main()
