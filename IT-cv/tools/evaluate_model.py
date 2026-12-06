"""模型评估报告生成器：准确率、每类 P/R/F1、混淆矩阵、阈值扫描与耗时。

输出三份东西（都落在 docs/ 下）：
- docs/模型评估报告.md   给人看，可直接贴进答辩材料与测试报告
- docs/confusion_matrix.png  混淆矩阵图，答辩 PPT 用
- docs/eval_report.json  机器可读，便于回归对比

为什么单独做评估而不是只信 train_report.json：
训练脚本的验证集指标是"同分布"的，换分辨率/换拍摄角度/换设备都会掉。
本脚本对任意目录（默认取 dataset/split/val.txt）重跑一遍，并额外做一次阈值扫描，
用来回答"0.60 这个采信阈值是怎么定的、调高调低会怎样"。

用法：
    python tools/evaluate_model.py                       # 验证集
    python tools/evaluate_model.py --data-dir dataset/shift_test
    python tools/evaluate_model.py --val-list dataset/split/val.txt --out docs
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from app import model as cv_model
from app.labels import LABELS, LABEL_ZH
from app.preprocess import decode_image, to_model_input

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/System/Library/Fonts/PingFang.ttc",
]


def _font(size: int):
    for p in FONT_CANDIDATES:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def load_items(val_list: Path | None, data_dir: Path | None, limit: int = 0):
    items = []
    project_root = Path(__file__).resolve().parent.parent
    if val_list and val_list.exists():
        for line in val_list.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rel, label = line.split("\t")[:2]
            # 清单里的路径可能相对 dataset/（split_dataset.py 的写法）或相对项目根
            for cand in (val_list.parent.parent / rel, project_root / rel, Path(rel)):
                if cand.exists():
                    items.append((cand, label))
                    break
    if data_dir and data_dir.exists():
        for cls in LABELS:
            for ext in ("*.jpg", "*.png"):
                items.extend((Path(f), cls) for f in sorted(data_dir.glob(f"{cls}/{ext}")))
    if limit:
        # 每类最多 limit 张
        picked, counts = [], Counter()
        for p, label in items:
            if counts[label] >= limit:
                continue
            counts[label] += 1
            picked.append((p, label))
        items = picked
    return items


def evaluate(items):
    y_true, y_pred, conf, costs, details = [], [], [], [], []
    for path, label in items:
        rgb = decode_image(path.read_bytes())
        r = cv_model.predict(to_model_input(rgb))
        y_true.append(LABELS.index(label))
        y_pred.append(LABELS.index(r["label"]))
        conf.append(r["confidence"])
        costs.append(r["cost_ms"])
        details.append({
            "file": path.as_posix(),
            "true": label,
            "pred": r["label"],
            "confidence": r["confidence"],
            "decision": r["decision"],
            "need_confirm": r["need_confirm"],
        })
    return y_true, y_pred, conf, costs, details


def per_class_metrics(y_true, y_pred, n: int):
    cm = np.zeros((n, n), dtype=int)
    for t, p in zip(y_true, y_pred):
        cm[t, p] += 1
    per_class = {}
    for i, name in enumerate(LABELS):
        tp = int(cm[i, i])
        support = int(cm[i].sum())
        pred_total = int(cm[:, i].sum())
        precision = tp / pred_total if pred_total else 0.0
        recall = tp / support if support else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        per_class[name] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": support,
        }
    return cm, per_class


def threshold_sweep(conf, y_true, y_pred, thresholds=(0.30, 0.40, 0.50, 0.55, 0.60, 0.65, 0.70, 0.80, 0.90)):
    rows = []
    n = len(conf)
    for t in thresholds:
        accepted = [i for i, c in enumerate(conf) if c >= t]
        if not accepted:
            rows.append({"threshold": t, "auto_accept_rate": 0.0,
                         "accuracy_on_accepted": None, "risk": None})
            continue
        acc = sum(1 for i in accepted if y_true[i] == y_pred[i]) / len(accepted)
        rows.append({
            "threshold": t,
            "auto_accept_rate": round(len(accepted) / n, 4),
            "accuracy_on_accepted": round(acc, 4),
            "risk": round(1 - acc, 4),
        })
    return rows


def draw_confusion(cm: np.ndarray, out: Path) -> None:
    """用 PIL 画混淆矩阵：颜色深浅表示数量，格内写数字。"""
    n = cm.shape[0]
    cell, pad, left, top = 78, 6, 190, 92
    w = left + n * (cell + pad) + 40
    h = top + n * (cell + pad) + 70
    img = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(img)
    f_title, f_axis, f_cell = _font(26), _font(15), _font(17)

    d.text((left, 24), "混淆矩阵（行=真实类别，列=预测类别）", font=f_title, fill=(31, 56, 100))
    mx = int(cm.max()) or 1
    for i in range(n):
        for j in range(n):
            v = int(cm[i, j])
            # 对角线用蓝色系，误判用橙红系
            ratio = v / mx
            if i == j:
                color = (int(255 - 155 * ratio), int(255 - 105 * ratio), int(255 - 55 * ratio))
            else:
                color = (255, int(255 - 130 * ratio), int(255 - 160 * ratio)) if v else (246, 246, 246)
            x0, y0 = left + j * (cell + pad), top + i * (cell + pad)
            d.rectangle([x0, y0, x0 + cell, y0 + cell], fill=color, outline=(210, 210, 210))
            if v:
                tw = d.textlength(str(v), font=f_cell)
                d.text((x0 + (cell - tw) / 2, y0 + cell / 2 - 11), str(v), font=f_cell,
                       fill=(20, 20, 20))
        d.text((12, top + i * (cell + pad) + cell / 2 - 10), LABELS[i], font=f_axis, fill=(60, 60, 60))
    for j in range(n):
        # 列标题用 3 字母缩写，完整名称在左侧行标题里
        abbr = {"SYSTEM_CRASH": "SYS", "APP_ERROR": "APP", "NETWORK": "NET", "PRINTER": "PRI",
                "DISK": "DSK", "ACCOUNT": "ACC", "HARDWARE": "HWD", "OTHER": "OTH"}[LABELS[j]]
        tw = d.textlength(abbr, font=f_axis)
        d.text((left + j * (cell + pad) + (cell - tw) / 2, 62), abbr, font=f_axis, fill=(90, 90, 90))
    img.save(out)
    print(f"混淆矩阵图: {out}")


def build_markdown(report: dict, out: Path) -> None:
    per = report["per_class"]
    cm = report["confusion_matrix"]
    lines = [
        "# 屏幕故障分类模型评估报告",
        "",
        f"- 模型版本：{report['model_version']}",
        f"- 评估数据：{report['data_source']}（{report['num_images']} 张）",
        f"- 生成时间：{report['generated_at']}",
        f"- 采信阈值：{report['threshold']}",
        "",
        "## 1 总体指标",
        "",
        "| 指标 | 数值 |",
        "| --- | --- |",
        f"| 准确率（Accuracy） | {report['accuracy']:.4f} |",
        f"| 宏平均 F1（Macro F1） | {report['macro_f1']:.4f} |",
        f"| 低置信占比（需人工确认） | {report['low_confidence_rate']:.4f} |",
        f"| 平均置信度 | {report['avg_confidence']:.4f} |",
        f"| 纯推理耗时 平均 / P95 | {report['latency_ms']['avg']} / {report['latency_ms']['p95']} ms |",
        "",
        "## 2 每类指标",
        "",
        "| 类别 | 中文 | 精确率 P | 召回率 R | F1 | 样本数 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for name in LABELS:
        m = per[name]
        lines.append(f"| {name} | {LABEL_ZH[name]} | {m['precision']:.3f} | {m['recall']:.3f} "
                     f"| {m['f1']:.3f} | {m['support']} |")

    lines += ["", "## 3 混淆矩阵", "",
              "行是真实类别，列是预测类别，对角线为判对数量。图见 `docs/confusion_matrix.png`。", "",
              "| 真实\\预测 | " + " | ".join(LABELS) + " |",
              "| --- | " + " | ".join(["---"] * len(LABELS)) + " |"]
    for i, name in enumerate(LABELS):
        lines.append(f"| {name} | " + " | ".join(str(v) for v in cm[i]) + " |")

    lines += ["", "## 4 采信阈值扫描", "",
              "回答“0.60 是怎么定的”：阈值越高，自动采信的比例越低、但采信后的错误越少。",
              "",
              "| 阈值 | 自动采信比例 | 采信样本准确率 | 采信风险（错误率） |",
              "| --- | --- | --- | --- |"]
    for r in report["threshold_sweep"]:
        acc = "-" if r["accuracy_on_accepted"] is None else f"{r['accuracy_on_accepted']:.4f}"
        risk = "-" if r["risk"] is None else f"{r['risk']:.4f}"
        lines.append(f"| {r['threshold']:.2f} | {r['auto_accept_rate']:.4f} | {acc} | {risk} |")

    lines += ["", "## 5 错判样例（最多 10 条）", ""]
    if report["errors"]:
        lines += ["| 文件 | 真实 | 预测 | 置信度 | 判定 |", "| --- | --- | --- | --- | --- |"]
        for e in report["errors"][:10]:
            lines.append(f"| {e['file']} | {e['true']} | {e['pred']} | {e['confidence']:.4f} | {e['decision']} |")
    else:
        lines.append("评估集内没有错判样本。注意：这只说明当前评估集与训练数据同分布，不代表真实场景无错。")

    lines += ["", "## 6 结论与用法", "",
              "- 本报告的准确率只对当前评估集成立；合成/演示数据上的高分不能直接当作上线依据。",
              "- 真实数据到位后，用同一命令重跑本报告，对比新旧数字即可判断模型是否退化。",
              "- 阈值扫描用于支撑 0.60 的取舍：若业务更怕误分派，可上调到 0.65—0.70；更怕漏识别则下调。",
              ""]
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"评估报告: {out}")


def main() -> None:
    parser = argparse.ArgumentParser(description="生成模型评估报告")
    parser.add_argument("--val-list", default="dataset/split/val.txt")
    parser.add_argument("--data-dir", default="")
    parser.add_argument("--limit", type=int, default=0, help="每类最多评估 N 张，0 表示全部")
    parser.add_argument("--out", default="docs")
    parser.add_argument("--threshold", type=float, default=0.6)
    args = parser.parse_args()

    if not cv_model.is_ready():
        raise SystemExit("模型未加载，请检查 models/screen_fault.onnx")

    data_dir = Path(args.data_dir) if args.data_dir else None
    items = load_items(Path(args.val_list) if not data_dir else None, data_dir, args.limit)
    if not items:
        raise SystemExit("没有可评估的图片，请检查 --val-list 或 --data-dir")

    source = f"{data_dir.as_posix()}" if data_dir else f"{args.val_list}"
    print(f"评估 {len(items)} 张，来源 {source}")

    y_true, y_pred, conf, costs, details = evaluate(items)
    n = len(LABELS)
    cm, per_class = per_class_metrics(y_true, y_pred, n)
    accuracy = sum(1 for t, p in zip(y_true, y_pred) if t == p) / len(y_true)
    macro_f1 = float(np.mean([per_class[c]["f1"] for c in LABELS]))
    low_conf = sum(1 for c in conf if c < args.threshold) / len(conf)

    report = {
        "model_version": cv_model.MODEL_VERSION,
        "data_source": source,
        "num_images": len(items),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "threshold": args.threshold,
        "accuracy": round(accuracy, 4),
        "macro_f1": round(macro_f1, 4),
        "low_confidence_rate": round(low_conf, 4),
        "avg_confidence": round(float(np.mean(conf)), 4),
        "latency_ms": {
            "avg": round(float(np.mean(costs)), 1),
            "p95": round(float(np.percentile(costs, 95)), 1),
            "max": int(max(costs)),
        },
        "per_class": per_class,
        "confusion_matrix": cm.tolist(),
        "threshold_sweep": threshold_sweep(conf, y_true, y_pred),
        "errors": [d for d in details if d["true"] != d["pred"]],
        "results": details if len(details) <= 200 else [],
    }

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "eval_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    draw_confusion(cm, out / "confusion_matrix.png")
    build_markdown(report, out / "模型评估报告.md")

    print(f"\n准确率 {accuracy:.4f}，宏平均 F1 {macro_f1:.4f}，"
          f"低置信占比 {low_conf:.4f}，耗时 P95 {report['latency_ms']['p95']} ms")


if __name__ == "__main__":
    main()
