"""生成分类任务的标注清单（dataset/labels.csv）。

为什么要这份清单：
- 实训指导书 4.4 要求"标注文件与图片同名同数"，那是目标检测（YOLO）的口径；
  本项目的 CV 任务是**图像分类**，一张图对应一个类别，不需要画框。分类任务的
  标注就是"图片 → 类别"的映射，因此用一份清单文件统一记录，等价于 YOLO 的
  labels 目录，且能被训练、评估、划分三处共用。
- 清单同时记录类别编号、图片尺寸、MD5 与划分归属，可直接回答答辩时的
  "标注文件在哪、有多少条、哪张图属于验证集"。

用法：
    python tools/build_label_index.py
    python tools/build_label_index.py --data-dir dataset/raw --out dataset/labels.csv
"""

from __future__ import annotations

import argparse
import csv
import glob
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image

from app.config import BASE_DIR

# 与 app/labels.py 的 LABELS 顺序保持一致
CLASSES = [
    "SYSTEM_CRASH", "APP_ERROR", "NETWORK", "PRINTER",
    "DISK", "ACCOUNT", "HARDWARE", "OTHER",
]

HEADER = ["file", "label", "class_id", "width", "height", "md5", "split"]


def md5_of(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_split(data_dir: Path) -> dict[str, str]:
    """读取 dataset/split/train.txt、val.txt，返回 {绝对路径: split}。"""
    split: dict[str, str] = {}
    for name, tag in (("train.txt", "train"), ("val.txt", "val")):
        path = data_dir.parent / "split" / name
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rel = line.split("\t")[0]
            split[(data_dir.parent / rel).resolve().as_posix()] = tag
    return split


def main() -> None:
    parser = argparse.ArgumentParser(description="生成分类标注清单")
    parser.add_argument("--data-dir", default="dataset/raw")
    parser.add_argument("--out", default="dataset/labels.csv")
    args = parser.parse_args()

    root = Path(args.data_dir)
    if not root.exists():
        raise SystemExit(f"数据目录不存在: {root}")

    split_map = load_split(root)
    rows = []
    missing: list[str] = []
    for cls in CLASSES:
        cls_dir = root / cls
        if not cls_dir.exists():
            missing.append(cls)
            continue
        for f in sorted(glob.glob(str(cls_dir / "*.jpg")) + glob.glob(str(cls_dir / "*.jpeg"))
                        + glob.glob(str(cls_dir / "*.png"))):
            p = Path(f)
            try:
                with Image.open(p) as im:
                    width, height = im.size
            except Exception:
                width = height = ""
            rows.append({
                "file": p.relative_to(BASE_DIR).as_posix() if p.is_relative_to(BASE_DIR) else p.as_posix(),
                "label": cls,
                "class_id": CLASSES.index(cls),
                "width": width,
                "height": height,
                "md5": md5_of(p),
                "split": split_map.get(p.resolve().as_posix(), "unassigned"),
            })

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=HEADER)
        writer.writeheader()
        writer.writerows(rows)

    print(f"标注清单已写入 {out}，共 {len(rows)} 条")
    for cls in CLASSES:
        n = sum(1 for r in rows if r["label"] == cls)
        print(f"  {cls:<14} {n:>4}")
    if missing:
        print(f"[警告] 缺少类别目录: {', '.join(missing)}")
    print(f"  训练集 {sum(1 for r in rows if r['split'] == 'train')} 条，"
          f"验证集 {sum(1 for r in rows if r['split'] == 'val')} 条，"
          f"未划分 {sum(1 for r in rows if r['split'] == 'unassigned')} 条")
    dup = len(rows) - len({r['md5'] for r in rows})
    print(f"  重复 MD5 {dup} 条")


if __name__ == "__main__":
    main()
