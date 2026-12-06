"""数据集划分：训练集 : 验证集 = 8 : 2，分层抽样，固定随机种子。

对应实训指导书 4.5。划分结果写入 dataset/split/train.txt 与 val.txt，
每行格式为 “相对路径<TAB>类别”，训练脚本与统计脚本都读这两份清单。

用法：
    python tools/split_dataset.py
    python tools/split_dataset.py --data-dir dataset/raw --val-ratio 0.2 --seed 42
"""

from __future__ import annotations

import argparse
import glob
import random
from pathlib import Path

CLASSES = [
    "SYSTEM_CRASH", "APP_ERROR", "NETWORK", "PRINTER",
    "DISK", "ACCOUNT", "HARDWARE", "OTHER",
]


def main() -> None:
    parser = argparse.ArgumentParser(description="8:2 分层划分数据集")
    parser.add_argument("--data-dir", default="dataset/raw")
    parser.add_argument("--out-dir", default="dataset/split")
    parser.add_argument("--val-ratio", type=float, default=0.2)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    root = Path(args.data_dir).resolve()
    rng = random.Random(args.seed)
    train, val = [], []

    for cls in CLASSES:
        files = sorted(
            glob.glob(str(root / cls / "*.jpg"))
            + glob.glob(str(root / cls / "*.jpeg"))
            + glob.glob(str(root / cls / "*.png"))
        )
        if not files:
            print(f"[警告] 类别 {cls} 没有图片，已跳过")
            continue
        rng.shuffle(files)
        n_val = max(1, int(round(len(files) * args.val_ratio))) if len(files) > 2 else 0
        val.extend((f, cls) for f in files[:n_val])
        train.extend((f, cls) for f in files[n_val:])
        print(f"{cls:<14} 总数 {len(files):>3}  训练 {len(files) - n_val:>3}  验证 {n_val:>2}")

    rng.shuffle(train)
    rng.shuffle(val)

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in (("train.txt", train), ("val.txt", val)):
        with (out / name).open("w", encoding="utf-8") as f:
            for path, cls in rows:
                rel = Path(path).relative_to(root.parent).as_posix()
                f.write(f"{rel}\t{cls}\n")
    print(f"\n训练 {len(train)} 条 -> {out / 'train.txt'}")
    print(f"验证 {len(val)} 条 -> {out / 'val.txt'}（seed={args.seed}）")


if __name__ == "__main__":
    main()
