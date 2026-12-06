"""生成 OpenCV 五项预处理的示例出图，供 5.2 演示与文档截图使用。

对应实训指导书 5.7 交付物 1：五类操作各有示例，**且能对数据集批量执行**。

用法：
    python tools/preprocess_demo.py                     # 单张示例，写入 docs/preprocess_demo
    python tools/preprocess_demo.py --img xx.jpg        # 指定图片
    python tools/preprocess_demo.py --batch 1           # 每类抽 1 张批量执行，写入 batch/ 子目录
    python tools/preprocess_demo.py --batch 2 --classes NETWORK PRINTER
"""

from __future__ import annotations

import argparse
import glob
import sys
from pathlib import Path

# 允许以 `python tools/preprocess_demo.py` 的方式直接运行
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2

from app.labels import LABELS
from app.preprocess import decode_image, five_ops, to_model_input


def process_one(image_path: Path, out_dir: Path) -> None:
    rgb = decode_image(image_path.read_bytes())
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, arr in five_ops(rgb).items():
        cv2.imwrite(str(out_dir / f"{name}.jpg"), arr)
    tensor = to_model_input(rgb)
    print(f"  {image_path.name:<24} {rgb.shape[1]}x{rgb.shape[0]} -> {out_dir}  "
          f"tensor={tensor.shape} min={tensor.min():.2f} max={tensor.max():.2f}")


def main() -> None:
    parser = argparse.ArgumentParser(description="OpenCV 预处理五项示例")
    parser.add_argument("--img", default="", help="示例图片；缺省时自动取数据集第一张")
    parser.add_argument("--out", default="docs/preprocess_demo")
    parser.add_argument("--batch", type=int, default=0, help="每类抽取 N 张批量执行，0 表示只做单张示例")
    parser.add_argument("--data-dir", default="dataset/raw")
    parser.add_argument("--classes", nargs="*", default=None, help="限定类别，缺省为全部 8 类")
    args = parser.parse_args()

    out = Path(args.out)
    classes = args.classes or LABELS

    # ---- 批量模式：每类抽 N 张，验证“对数据集批量执行”
    if args.batch > 0:
        total = 0
        print(f"批量预处理：每类 {args.batch} 张，类别 {', '.join(classes)}")
        for cls in classes:
            files = sorted(glob.glob(str(Path(args.data_dir) / cls / "*.jpg")))
            if not files:
                print(f"  [跳过] {cls} 没有图片")
                continue
            for f in files[: args.batch]:
                p = Path(f)
                process_one(p, out / "batch" / cls / p.stem)
                total += 1
        print(f"完成，共处理 {total} 张；每张 7 个中间结果写入 {out / 'batch'}")
        return

    # ---- 单张模式
    image_path = args.img
    if not image_path:
        cands = sorted(glob.glob(str(Path(args.data_dir) / "*" / "*.jpg")))
        if not cands:
            raise SystemExit("没有找到示例图片，请先运行 tools/make_demo_dataset.py")
        image_path = cands[0]

    raw = Path(image_path).read_bytes()
    rgb = decode_image(raw)
    print(f"示例图片: {image_path}  尺寸 {rgb.shape[1]}×{rgb.shape[0]}")
    out.mkdir(parents=True, exist_ok=True)
    for name, arr in five_ops(rgb).items():
        path = out / f"{name}.jpg"
        cv2.imwrite(str(path), arr)
        print(f"  {name:<14} {arr.shape} -> {path}")

    tensor = to_model_input(rgb)
    print(f"模型输入张量: shape={tensor.shape} dtype={tensor.dtype} "
          f"min={tensor.min():.3f} max={tensor.max():.3f}")
    print(f"示例图已写入 {out}")


if __name__ == "__main__":
    main()
