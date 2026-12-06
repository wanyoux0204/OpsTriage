"""图像批量预处理：统一尺寸、去重、统计类别分布。

对应实训指导书 4.7「图像批量缩放（保持比例，短边缩到 640，居中填充到 640×640）」。
原始图片只读不改，结果写入 dataset/images_resized。

用法：
    python tools/prepare_images.py
    python tools/prepare_images.py --src dataset/raw --dst dataset/images_resized
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import os
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

SIZE = 640


def md5_of(path: str) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def letterbox(img: np.ndarray, size: int = SIZE) -> np.ndarray:
    """保持比例缩放后居中填充到 size×size。

    缩放基准取长边（scale = size / max(h, w)）：指导书的“短边 640”在竖向照片上
    等价，但宽屏截图（1280×800）若按短边缩放会把宽度撑到 1024，放不进 640 画布。
    以长边为准可以保证任意宽高比的图片都不会溢出画布。
    """
    h, w = img.shape[:2]
    scale = size / max(h, w)
    img = cv2.resize(img, (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                     interpolation=cv2.INTER_AREA)
    h, w = img.shape[:2]
    canvas = np.full((size, size, 3), 114, dtype=np.uint8)
    top, left = max(0, (size - h) // 2), max(0, (size - w) // 2)
    canvas[top:top + h, left:left + w] = img
    return canvas


def main() -> None:
    parser = argparse.ArgumentParser(description="批量缩放并去重")
    parser.add_argument("--src", default="dataset/raw")
    parser.add_argument("--dst", default="dataset/images_resized")
    parser.add_argument("--size", type=int, default=SIZE)
    parser.add_argument("--dry-run", action="store_true", help="只统计不写文件")
    args = parser.parse_args()

    src, dst = Path(args.src), Path(args.dst)
    if not src.exists():
        raise SystemExit(f"源目录不存在: {src}")

    seen: dict[str, str] = {}
    dup, skipped, written = [], 0, 0
    dist = Counter()

    for cls_dir in sorted([d for d in src.iterdir() if d.is_dir()]):
        cls = cls_dir.name
        for f in sorted(glob.glob(str(cls_dir / "*.jpg")) + glob.glob(str(cls_dir / "*.jpeg"))
                        + glob.glob(str(cls_dir / "*.png"))):
            img = cv2.imread(f)
            if img is None:
                skipped += 1
                print(f"[跳过] 无法读取 {f}")
                continue
            digest = md5_of(f)
            if digest in seen:
                dup.append((f, seen[digest]))
                continue
            seen[digest] = f
            dist[cls] += 1
            if args.dry_run:
                continue
            out_dir = dst / cls
            out_dir.mkdir(parents=True, exist_ok=True)
            name = Path(f).stem + ".jpg"
            cv2.imwrite(str(out_dir / name), letterbox(img, args.size),
                        [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            written += 1

    print("\n===== 预处理统计 =====")
    for cls, n in dist.items():
        print(f"  {cls:<14} {n:>4} 张")
    print(f"有效 {sum(dist.values())} 张，重复 {len(dup)} 张，读取失败 {skipped} 张")
    for a, b in dup[:10]:
        print(f"  [重复] {os.path.basename(a)} == {os.path.basename(b)}")
    if not args.dry_run:
        print(f"已写出 {written} 张到 {dst}")


if __name__ == "__main__":
    main()
