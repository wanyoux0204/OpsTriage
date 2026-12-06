"""标注自查：分类清单（dataset/labels.csv）与 YOLO 标注文件（dataset/labels/*.txt）两种模式。

对应实训指导书 4.4 末尾的自查。本项目的 CV 任务是图像分类，一张图一个类别，
标注等价于"图片 → 类别"的清单，因此默认检查 `dataset/labels.csv`；
真实数据若按 LabelImg 画了框，用 `--mode yolo` 检查 YOLO 文件。

用法：
    python tools/check_labels.py                    # 自动识别：有 labels.csv 查清单，否则查 YOLO
    python tools/check_labels.py --mode cls
    python tools/check_labels.py --mode yolo --images dataset/images --labels dataset/labels
"""

from __future__ import annotations

import argparse
import csv
import glob
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def resolve(path_str: str) -> Path:
    """清单里存的是相对项目根目录的路径，换工作目录执行时按根目录解析。"""
    p = Path(path_str)
    if p.is_absolute():
        return p
    if p.exists():
        return p
    return PROJECT_ROOT / p

CLASSES_FALLBACK = [
    "SYSTEM_CRASH", "APP_ERROR", "NETWORK", "PRINTER",
    "DISK", "ACCOUNT", "HARDWARE", "OTHER",
]


def read_classes(path: Path) -> list[str]:
    if path.exists():
        return [x.strip() for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    return CLASSES_FALLBACK


def check_cls(index: Path, data_dir: Path, classes: list[str]) -> bool:
    if not index.exists():
        print(f"未找到分类标注清单 {index}，先运行 python tools/build_label_index.py")
        return False

    with index.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    bad_label, bad_id, missing_file, dup = [], [], [], []
    seen: set[str] = set()
    for r in rows:
        f = resolve(r["file"])
        if not f.exists():
            missing_file.append(r["file"])
        if r["label"] not in classes:
            bad_label.append(r["file"])
        else:
            want = classes.index(r["label"])
            if str(want) != str(r["class_id"]):
                bad_id.append((r["file"], r["class_id"], want))
        if r["file"] in seen:
            dup.append(r["file"])
        seen.add(r["file"])

    images = []
    for cls in classes:
        for ext in ("*.jpg", "*.jpeg", "*.png"):
            images.extend(glob.glob(str(data_dir / cls / ext)))
    def key(p: str) -> str:
        rp = resolve(p)
        try:
            return rp.relative_to(PROJECT_ROOT).as_posix()
        except ValueError:
            return rp.as_posix()

    extra = [p for p in images if key(p) not in seen]

    print(f"清单 {len(rows)} 条，图片 {len(images)} 张，类别数 {len(classes)}")
    for cls in classes:
        n = sum(1 for r in rows if r["label"] == cls)
        print(f"  {cls:<14} {n:>4}")
    print(f"文件不存在 {len(missing_file)} 条；类别非法 {len(bad_label)} 条；"
          f"类别编号不符 {len(bad_id)} 条；重复登记 {len(dup)} 条；未登记图片 {len(extra)} 张")
    for name, items in (("文件不存在", missing_file), ("类别非法", bad_label),
                        ("未登记", [Path(x).as_posix() for x in extra])):
        for x in items[:3]:
            print(f"  [{name}] {x}")

    ok = not (missing_file or bad_label or bad_id or dup or extra) and len(rows) == len(images)
    print("标注自查通过" if ok else "标注自查未通过，请按上面的提示修正后重跑")
    return ok


def check_yolo(images_dir: Path, labels_dir: Path, classes: list[str]) -> bool:
    images = sorted(glob.glob(str(images_dir / "*.*")))
    labels = sorted(glob.glob(str(labels_dir / "*.txt")))
    if not labels:
        print(f"未找到 YOLO 标注文件（{labels_dir}）。若使用分类清单，请用 --mode cls。")
        return False

    n_cls = len(classes)
    print(f"图片 {len(images)} 张，标注 {len(labels)} 个，类别数 {n_cls}")

    empty, bad, out_of_range = [], [], []
    for f in labels:
        if Path(f).stat().st_size == 0:
            empty.append(f)
            continue
        for line_no, line in enumerate(Path(f).read_text(encoding="utf-8").splitlines(), 1):
            parts = line.split()
            if len(parts) != 5:
                bad.append((f, line_no, line))
                break
            try:
                cid = int(float(parts[0]))
                vals = [float(v) for v in parts[1:]]
            except ValueError:
                bad.append((f, line_no, line))
                break
            if cid < 0 or (n_cls and cid >= n_cls) or any(v < 0 or v > 1 for v in vals):
                out_of_range.append((f, line_no, line))
                break

    print(f"空标注文件 {len(empty)} 个")
    for f in empty[:5]:
        print(f"  [空] {Path(f).name}")
    print(f"格式异常 {len(bad)} 个")
    for f, n, line in bad[:5]:
        print(f"  [格式] {Path(f).name}:{n} -> {line}")
    print(f"取值越界 {len(out_of_range)} 个")
    for f, n, line in out_of_range[:5]:
        print(f"  [越界] {Path(f).name}:{n} -> {line}")

    if len(images) != len(labels):
        print(f"[提示] 图片与标注数量不一致，差 {abs(len(images) - len(labels))} 个")
    ok = not (empty or bad or out_of_range) and len(images) == len(labels)
    print("标注自查通过" if ok else "标注自查未通过")
    return ok


def main() -> None:
    parser = argparse.ArgumentParser(description="标注自查")
    parser.add_argument("--mode", choices=["auto", "cls", "yolo"], default="auto")
    parser.add_argument("--index", default="dataset/labels.csv")
    parser.add_argument("--data-dir", default="dataset/raw")
    parser.add_argument("--images", default="dataset/images")
    parser.add_argument("--labels", default="dataset/labels")
    parser.add_argument("--classes", default="dataset/classes.txt")
    args = parser.parse_args()

    classes = read_classes(Path(args.classes))
    mode = args.mode
    if mode == "auto":
        mode = "cls" if Path(args.index).exists() else "yolo"

    if mode == "cls":
        ok = check_cls(Path(args.index), Path(args.data_dir), classes)
    else:
        ok = check_yolo(Path(args.images), Path(args.labels), classes)
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
