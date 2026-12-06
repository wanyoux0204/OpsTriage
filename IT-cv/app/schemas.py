"""接口数据模型：统一响应结构 + CV 预测结果字段。

统一响应结构按概要设计 5.3：code / errCode / message / data / requestId。
字段命名同时满足实训指导书 5.6 的返回要求（label、label_zh、confidence、top3、cost_ms）。
"""

from __future__ import annotations

from typing import Any, List, Optional

from pydantic import BaseModel, Field


class Candidate(BaseModel):
    """Top-N 候选项。prob 与 confidence 同义，prob 沿用实训指导书 5.6 的字段名。"""

    label: str = Field(description="细标签常量，如 NETWORK")
    label_zh: str = Field(description="细标签中文名，如 网络故障")
    category_major: str = Field(description="大类常量，如 NETWORK")
    prob: float = Field(description="该类别的概率，0—1")


class PredictData(BaseModel):
    # 结论
    label: str = Field(description="Top-1 细标签")
    label_zh: str = Field(description="Top-1 中文名")
    category_major: str = Field(description="大类 DEVICE/NETWORK/ENVIRONMENT/OTHER")
    category_major_zh: str = Field(description="大类中文名")
    confidence: float = Field(description="置信度，取 Top-1 概率")
    threshold: float = Field(description="当前采信阈值，默认 0.60")
    need_confirm: bool = Field(description="是否需要人工确认（置信度低于阈值）")
    review_status: str = Field(description="NONE / LOW_CONFIDENCE / CORRECTED")
    decision: str = Field(description="AUTO_ACCEPT / WAIT_CONFIRM / NON_FAULT / DEGRADED")
    is_nonfault: bool = Field(description="是否为非故障或无关截图，不计入准确率")
    suggest_dept: str = Field(description="建议分派部门，仅作提示，最终由工单服务落库")

    # 候选与运行信息
    top3: List[Candidate] = Field(description="Top-3 候选，概率约为 1")
    model_version: str = Field(description="模型版本")
    cost_ms: int = Field(description="推理耗时（毫秒）")

    # 输入画像，便于排查“为什么识别错”
    image_width: int = Field(description="原图宽度")
    image_height: int = Field(description="原图高度")


class ApiResponse(BaseModel):
    code: int = 0
    errCode: str = "SUCCESS"
    message: str = "ok"
    data: Optional[Any] = None
    requestId: str = ""


class ModelInfo(BaseModel):
    model_version: str
    labels: List[str]
    label_zh: dict
    label_to_major: dict
    threshold: float
    metrics: dict = Field(default_factory=dict)
    trained_at: str = ""
    provider: str = ""
    input_shape: List[Any] = Field(default_factory=list)
