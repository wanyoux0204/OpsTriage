"""把 PyTorch 权重导出为 ONNX，并校验模型可用。

之所以单独提供脚本：训练与导出解耦后，换设备、换框架都能复现同一份推理图；
服务端只依赖 ONNX Runtime，不需要装 PyTorch。

用法：
    python export_onnx.py                         # 读 models/cv_model.pth
    python export_onnx.py --weights models/cv_model.pth --out models/screen_fault.onnx
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from PIL import Image

from app.labels import LABELS
from app.preprocess import to_model_input

IMG_SIZE = 224


def build_empty_model(num_classes: int) -> nn.Module:
    """结构必须与训练时完全一致：resnet18 + 替换 fc。"""
    import torchvision.models as models

    model = models.resnet18(weights=None)
    model.fc = nn.Linear(model.fc.in_features, num_classes)
    return model


def export_onnx(model: nn.Module, out_path: Path, opset: int = 17) -> Path:
    model.eval()
    dummy = torch.randn(1, 3, IMG_SIZE, IMG_SIZE)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    kwargs = dict(
        input_names=["input"],
        output_names=["logits"],
        opset_version=opset,
        dynamic_axes={"input": {0: "batch"}, "logits": {0: "batch"}},
        do_constant_folding=True,
    )
    # torch 2.9+ 默认走 dynamo 导出器，显式关闭以保持旧的、稳定的导出路径
    try:
        torch.onnx.export(model, dummy, str(out_path), dynamo=False, **kwargs)
    except TypeError:
        torch.onnx.export(model, dummy, str(out_path), **kwargs)

    import onnx

    onnx.checker.check_model(str(out_path))
    print(f"ONNX 导出完成: {out_path}  ({out_path.stat().st_size / 1024 / 1024:.1f} MB)")
    return out_path


def verify(onnx_path: Path, image_path: str | None = None) -> None:
    import onnxruntime as ort

    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    name = sess.get_inputs()[0].name
    if image_path and Path(image_path).exists():
        img = Image.open(image_path).convert("RGB")
        x = to_model_input(np.asarray(img, dtype=np.uint8))
    else:
        x = np.zeros((1, 3, IMG_SIZE, IMG_SIZE), dtype=np.float32)
    out = sess.run(None, {name: x})[0]
    print(f"输入名={name} 输出形状={out.shape} dtype={out.dtype}")


def main() -> None:
    parser = argparse.ArgumentParser(description="导出 ONNX 模型")
    parser.add_argument("--weights", default="models/cv_model.pth")
    parser.add_argument("--out", default="models/screen_fault.onnx")
    parser.add_argument("--opset", type=int, default=17)
    parser.add_argument("--verify-image", default="", help="可选：用一张图片验证推理")
    args = parser.parse_args()

    weights = Path(args.weights)
    if not weights.exists():
        raise SystemExit(
            f"未找到权重文件 {weights}。请先运行 python train.py 生成权重；\n"
            "禁止导出随机初始化的模型充当可用模型。"
        )

    model = build_empty_model(len(LABELS))
    model.load_state_dict(torch.load(weights, map_location="cpu"))
    out = export_onnx(model, Path(args.out), opset=args.opset)
    verify(out, args.verify_image or None)


if __name__ == "__main__":
    main()
