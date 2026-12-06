"""图像预处理：OpenCV 五项基本操作 + 与训练完全一致的张量化。

对应实训指导书 5.2（读取、色彩空间转换、几何变换、滤波去噪、边缘检测/二值化）
与 5.3（HWC→CHW、0—1 归一化、ImageNet 均值方差）。

关键约束：训练与推理必须共用本模块的 `to_model_input`，否则会出现
“训练时一个预处理、推理时另一个预处理”的典型事故（附录 B 易错点）。
"""

from __future__ import annotations

import io
from typing import Dict

import cv2
import numpy as np
from PIL import Image, ImageOps

IMG_SIZE = 224
# ImageNet 预训练模型的标配参数，训练与推理必须一致
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def decode_image(raw: bytes) -> np.ndarray:
    """字节流 → RGB ndarray(uint8)。

    用 PIL 解码以正确处理 EXIF 方向、CMYK、灰度等异常图片；解码后统一转 RGB。
    解码失败抛 ValueError，由接口层转成 1002 FILE_INVALID。
    """
    if not raw:
        raise ValueError("empty file")
    try:
        img = Image.open(io.BytesIO(raw))
        img = ImageOps.exif_transpose(img)
        img = img.convert("RGB")
    except Exception as exc:  # noqa: BLE001 - 交给上层统一转错误码
        raise ValueError(f"invalid image: {exc}") from exc
    return np.asarray(img, dtype=np.uint8)


def to_model_input(rgb: np.ndarray, size: int = IMG_SIZE) -> np.ndarray:
    """RGB ndarray → 模型输入张量 [1,3,224,224] float32。

    步骤：BGR 色彩空间转换（与 OpenCV 生态一致）→ 双线性缩放到 224×224
    → 转回 RGB → 除以 255 → 减均值除标准差 → HWC 转 CHW → 增加 batch 维。
    """
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    bgr = cv2.resize(bgr, (size, size), interpolation=cv2.INTER_LINEAR)
    rgb_small = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    arr = rgb_small.astype(np.float32) / 255.0
    arr = (arr - MEAN) / STD
    arr = arr.transpose(2, 0, 1)          # HWC -> CHW
    return np.expand_dims(arr, axis=0).astype(np.float32)


def preprocess(raw: bytes, size: int = IMG_SIZE) -> np.ndarray:
    """接口层使用的组合入口：字节流直接得到模型输入。"""
    return to_model_input(decode_image(raw), size=size)


def preprocess_image(image: Image.Image, size: int = IMG_SIZE) -> np.ndarray:
    """兼容旧调用方式的 PIL 入口。"""
    return to_model_input(np.asarray(image.convert("RGB"), dtype=np.uint8), size=size)


def five_ops(rgb: np.ndarray) -> Dict[str, np.ndarray]:
    """5.2 的五项预处理示例，供 `tools/preprocess_demo.py` 落盘出图。

    返回的每一项都是可直接 cv2.imwrite 的 BGR/灰度图，用于课堂演示与文档截图。
    """
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)                       # 1) 转灰度
    resized = cv2.resize(bgr, (640, 640))                              # 2) 几何变换：缩放
    m = cv2.getRotationMatrix2D((320, 320), 15, 1.0)                   # 2) 几何变换：旋转
    rotated = cv2.warpAffine(resized, m, (640, 640))
    blur = cv2.GaussianBlur(bgr, (5, 5), 0)                            # 3) 高斯平滑
    median = cv2.medianBlur(bgr, 5)                                    # 3) 中值滤波
    _, otsu = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)  # 4) Otsu 二值化
    edges = cv2.Canny(gray, 60, 150)                                   # 5) Canny 边缘
    return {
        "01_gray": gray,
        "02_resized": resized,
        "03_rotated": rotated,
        "04_gaussian": blur,
        "05_median": median,
        "06_otsu": otsu,
        "07_canny": edges,
    }
