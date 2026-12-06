"""ResNet18 微调（冻结主干、只训练最后一层）并导出 ONNX。

对应实训指导书 5.4 / 5.5：
- 用 ImageNet 预训练 ResNet18，把 fc 换成 8 类，再用自己的数据训练最后一层；
- 训练完成后保存 weights 并导出 ONNX，供服务端用 ONNX Runtime 推理。

工程细节：
- 主干冻结时，特征只与输入有关，因此默认“先抽一次特征、再在特征上训练 fc”，
  与逐轮前向在数学上等价，但 CPU 上快一个数量级（560 张图约 1 分钟）。
- 需要每轮都做数据增强时用 --no-cache，走完整训练循环。
- 类别顺序、预处理、归一化参数与 app/labels.py、app/preprocess.py 共用同一份定义。

用法：
    python train.py                                   # 默认 dataset/raw，10 轮
    python train.py --epochs 8 --per-class 0          # 用真实数据重训
    python train.py --no-cache                        # 每轮重新做增强
"""

from __future__ import annotations

import argparse
import glob
import json
import math
import os
import random
import time
from datetime import datetime
from pathlib import Path
from typing import List, Tuple

import numpy as np
import torch
import torch.nn as nn
import torch.optim as optim
from PIL import Image, ImageEnhance, ImageFilter
from torch.utils.data import DataLoader, Dataset

from app.labels import LABEL_TO_MAJOR, LABEL_ZH, LABELS
from app.preprocess import to_model_input

IMG_SIZE = 224
SEED_DEFAULT = 42


# ------------------------------------------------------------------ 数据
def collect_samples(data_dir: Path, per_class_limit: int = 0) -> List[Tuple[str, int]]:
    items: List[Tuple[str, int]] = []
    for idx, cls in enumerate(LABELS):
        files = sorted(
            glob.glob(str(data_dir / cls / "*.jpg"))
            + glob.glob(str(data_dir / cls / "*.jpeg"))
            + glob.glob(str(data_dir / cls / "*.png"))
        )
        if per_class_limit > 0:
            files = files[:per_class_limit]
        if not files:
            raise SystemExit(f"类别目录为空或不存在: {data_dir / cls}")
        items.extend((f, idx) for f in files)
        print(f"  {cls:<14} {len(files):>4} 张")
    return items


def split_stratified(items: List[Tuple[str, int]], val_ratio: float, seed: int):
    rng = random.Random(seed)
    train, val = [], []
    for idx in range(len(LABELS)):
        group = [it for it in items if it[1] == idx]
        rng.shuffle(group)
        n_val = max(1, int(round(len(group) * val_ratio))) if len(group) > 2 else 0
        val.extend(group[:n_val])
        train.extend(group[n_val:])
    rng.shuffle(train)
    rng.shuffle(val)
    return train, val


def train_augment(img: Image.Image, rng: random.Random) -> Image.Image:
    if rng.random() < 0.5:
        img = img.transpose(Image.FLIP_LEFT_RIGHT)
    if rng.random() < 0.6:
        img = img.rotate(rng.uniform(-8, 8), resample=Image.BICUBIC, fillcolor=(0, 0, 0))
    if rng.random() < 0.4:
        img = img.filter(ImageFilter.GaussianBlur(rng.uniform(0.2, 0.8)))
    img = ImageEnhance.Brightness(img).enhance(rng.uniform(0.8, 1.2))
    img = ImageEnhance.Contrast(img).enhance(rng.uniform(0.85, 1.15))
    return img


class ScreenFaultDataset(Dataset):
    def __init__(self, items: List[Tuple[str, int]], train: bool = True, seed: int = 0):
        self.items = items
        self.train = train
        self.rng = random.Random(seed)

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, i: int):
        path, label = self.items[i]
        img = Image.open(path).convert("RGB")
        if self.train:
            img = train_augment(img, self.rng)
        tensor = to_model_input(np.asarray(img, dtype=np.uint8))[0]  # (3,224,224)
        return torch.from_numpy(tensor), label


# ------------------------------------------------------------------ 模型
def build_model(num_classes: int, pretrained: bool = True) -> nn.Module:
    import torchvision.models as models

    weights = models.ResNet18_Weights.DEFAULT if pretrained else None
    model = models.resnet18(weights=weights)
    for p in model.parameters():
        p.requires_grad = False
    model.fc = nn.Linear(model.fc.in_features, num_classes)
    return model


def extract_features(model: nn.Module, loader: DataLoader, device: torch.device):
    feat = nn.Sequential(*list(model.children())[:-1], nn.Flatten()).to(device).eval()
    xs, ys = [], []
    total = len(loader.dataset)
    done = 0
    with torch.no_grad():
        for x, y in loader:
            x = x.to(device)
            xs.append(feat(x).cpu())
            ys.append(y)
            done += x.size(0)
            print(f"\r  抽取特征 {done}/{total}", end="", flush=True)
    print()
    return torch.cat(xs), torch.cat(ys)


def evaluate(model: nn.Module, loader: DataLoader, device: torch.device):
    model.eval()
    correct, total = 0, 0
    all_pred, all_true = [], []
    with torch.no_grad():
        for x, y in loader:
            x, y = x.to(device), y.to(device)
            out = model(x)
            pred = out.argmax(1)
            correct += (pred == y).sum().item()
            total += y.size(0)
            all_pred.extend(pred.cpu().tolist())
            all_true.extend(y.cpu().tolist())
    acc = correct / max(1, total)
    return acc, all_true, all_pred


def metrics_from_confusion(y_true, y_pred, num_classes: int):
    cm = np.zeros((num_classes, num_classes), dtype=int)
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
    return cm.tolist(), per_class


# ------------------------------------------------------------------ 训练
def train(args) -> dict:
    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    random.seed(args.seed)
    device = torch.device("cpu")

    data_dir = Path(args.data_dir)
    print(f"数据目录: {data_dir}")
    items = collect_samples(data_dir, args.per_class)
    train_items, val_items = split_stratified(items, args.val_ratio, args.seed)
    print(f"训练集 {len(train_items)} 张，验证集 {len(val_items)} 张（8:2 分层划分，seed={args.seed}）")

    train_loader = DataLoader(
        ScreenFaultDataset(train_items, train=True, seed=args.seed),
        batch_size=args.batch_size, shuffle=False, num_workers=0,
    )
    val_loader = DataLoader(
        ScreenFaultDataset(val_items, train=False),
        batch_size=args.batch_size, shuffle=False, num_workers=0,
    )

    model = build_model(len(LABELS), pretrained=not args.no_pretrained).to(device)

    if args.no_cache:
        print("逐轮训练（每轮重新做数据增强）")
        model.train()
        crit = nn.CrossEntropyLoss()
        opt = optim.Adam(model.fc.parameters(), lr=args.lr)
        history = []
        for epoch in range(args.epochs):
            total, correct, loss_val = 0, 0, 0.0
            for step, (x, y) in enumerate(train_loader):
                x, y = x.to(device), y.to(device)
                opt.zero_grad()
                out = model(x)
                loss = crit(out, y)
                loss.backward()
                opt.step()
                loss_val = float(loss.item())
                total += y.size(0)
                correct += (out.argmax(1) == y).sum().item()
                if step % 10 == 0:
                    print(f"\r  epoch {epoch + 1}/{args.epochs} step {step} loss={loss_val:.4f}", end="")
            model.eval()
            val_acc, _, _ = evaluate(model, val_loader, device)
            model.train()
            history.append({"epoch": epoch + 1, "loss": round(loss_val, 4),
                            "train_acc": round(correct / total, 4), "val_acc": round(val_acc, 4)})
            print(f"\r  epoch {epoch + 1}/{args.epochs} loss={loss_val:.4f} "
                  f"train_acc={correct / total:.4f} val_acc={val_acc:.4f}")
    else:
        print("主干冻结 → 先抽一次特征，再在特征上训练最后一层")
        xf, yf = extract_features(model, train_loader, device)
        xv, yv = extract_features(model, val_loader, device)

        clf = nn.Linear(xf.shape[1], len(LABELS)).to(device)
        crit = nn.CrossEntropyLoss()
        opt = optim.Adam(clf.parameters(), lr=args.lr)
        history = []
        best_acc = -1.0
        for epoch in range(args.epochs):
            perm = torch.randperm(xf.size(0))
            clf.train()
            total, correct, loss_val = 0, 0, 0.0
            for start in range(0, xf.size(0), args.batch_size):
                idx = perm[start:start + args.batch_size]
                x, y = xf[idx].to(device), yf[idx].to(device)
                opt.zero_grad()
                out = clf(x)
                loss = crit(out, y)
                loss.backward()
                opt.step()
                loss_val = float(loss.item())
                total += y.size(0)
                correct += (out.argmax(1) == y).sum().item()
            clf.eval()
            with torch.no_grad():
                val_out = clf(xv.to(device)).argmax(1).cpu()
            val_acc = float((val_out == yv).float().mean().item())
            best_acc = max(best_acc, val_acc)
            history.append({"epoch": epoch + 1, "loss": round(loss_val, 4),
                            "train_acc": round(correct / total, 4), "val_acc": round(val_acc, 4)})
            print(f"  epoch {epoch + 1}/{args.epochs} loss={loss_val:.4f} "
                  f"train_acc={correct / total:.4f} val_acc={val_acc:.4f}")
        # 把训练好的分类头装回完整模型
        model.fc.load_state_dict(clf.state_dict())

    # 完整模型在验证集上的最终评估
    model.eval()
    val_acc, y_true, y_pred = evaluate(model, val_loader, device)
    cm, per_class = metrics_from_confusion(y_true, y_pred, len(LABELS))

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    weights_path = out_dir / "cv_model.pth"
    torch.save(model.state_dict(), weights_path)
    print(f"权重已保存: {weights_path}")

    # 导出 ONNX
    onnx_path = out_dir / "screen_fault.onnx"
    from export_onnx import export_onnx

    export_onnx(model, onnx_path)

    # 用 ONNX 实测 P95 推理耗时，作为概要设计 3.3 的验收指标
    p95_ms = measure_onnx_latency(onnx_path, val_items[: min(40, len(val_items))])

    report = {
        "model": "resnet18-fc",
        "labels": LABELS,
        "train_size": len(train_items),
        "val_size": len(val_items),
        "val_ratio": args.val_ratio,
        "seed": args.seed,
        "epochs": args.epochs,
        "batch_size": args.batch_size,
        "lr": args.lr,
        "pretrained": not args.no_pretrained,
        "feature_cache": not args.no_cache,
        "val_accuracy": round(val_acc, 4),
        "per_class": per_class,
        "confusion_matrix": cm,
        "history": history,
        "p95_latency_ms": p95_ms,
        "trained_at": datetime.now().isoformat(timespec="seconds"),
        "dataset_dir": str(data_dir),
    }
    (out_dir / "train_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    meta = {
        "model_version": args.version,
        "labels": LABELS,
        "label_zh": LABEL_ZH,
        "label_to_major": LABEL_TO_MAJOR,
        "threshold": 0.6,
        "metrics": {
            "val_accuracy": round(val_acc, 4),
            "per_class": per_class,
            "p95_latency_ms": p95_ms,
            "train_size": len(train_items),
            "val_size": len(val_items),
        },
        "trained_at": report["trained_at"],
        "input_size": IMG_SIZE,
        "normalize": {"mean": [0.485, 0.456, 0.406], "std": [0.229, 0.224, 0.225]},
    }
    (out_dir / "model_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("\n===== 训练结果 =====")
    print(f"验证集准确率: {val_acc:.4f}")
    for name, m in per_class.items():
        print(f"  {name:<14} P={m['precision']:.3f} R={m['recall']:.3f} F1={m['f1']:.3f} n={m['support']}")
    print(f"ONNX P95 推理耗时: {p95_ms} ms")
    return report


def measure_onnx_latency(onnx_path: Path, samples, rounds: int = 1) -> int:
    import onnxruntime as ort

    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    name = sess.get_inputs()[0].name
    times = []
    for _ in range(rounds):
        for path, _ in samples:
            img = Image.open(path).convert("RGB")
            x = to_model_input(np.asarray(img, dtype=np.uint8))
            t0 = time.perf_counter()
            sess.run(None, {name: x})
            times.append((time.perf_counter() - t0) * 1000)
    if not times:
        return 0
    return int(round(float(np.percentile(times, 95))))


def main() -> None:
    parser = argparse.ArgumentParser(description="训练屏幕故障分类模型并导出 ONNX")
    parser.add_argument("--data-dir", default="dataset/raw")
    parser.add_argument("--out", default="models")
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--val-ratio", type=float, default=0.2)
    parser.add_argument("--seed", type=int, default=SEED_DEFAULT)
    parser.add_argument("--per-class", type=int, default=0, help="每类只用前 N 张，0 表示全部")
    parser.add_argument("--no-pretrained", action="store_true", help="不加载 ImageNet 权重（离线环境）")
    parser.add_argument("--no-cache", action="store_true", help="逐轮前向训练，每轮重做增强")
    parser.add_argument("--version", default="v1.0.0")
    args = parser.parse_args()
    os.chdir(Path(__file__).resolve().parent)
    train(args)


if __name__ == "__main__":
    main()
