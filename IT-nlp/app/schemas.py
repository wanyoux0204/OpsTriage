from typing import Literal, Optional

from pydantic import BaseModel, Field

# 紧急度：落库与传输一律用英文常量，中文只在展示层出现
Urgency = Literal["HIGH", "MEDIUM", "LOW"]

# 意图：用 I01—I05 编码，避免与 CV 的 category_major 出现同名列不同含义
IntentCode = Literal["I01", "I02", "I03", "I04", "I05", "UNKNOWN"]

# 影响范围：UNKNOWN 表示调用方未提供，不参与紧急度修正
AffectedScope = Literal["SINGLE", "MULTI", "TEAM", "ALL", "UNKNOWN"]

# 判定来源：本地规则、大模型、兜底默认值
Source = Literal["RULE", "MODEL", "FALLBACK"]

# FAQ 知识库来源：后端维护、服务内置、大模型生成、转人工
KbSource = Literal["REMOTE", "LOCAL", "LLM", "NONE"]


class UrgencyIn(BaseModel):
    """紧急度判定入参。长度校验放在业务函数里做，便于统一返回 1001 而不是框架的 422。"""

    text: str = Field(..., description="故障描述，4—50 字")
    affectedScope: AffectedScope = Field("UNKNOWN", description="影响范围，缺省未知")


class IntentIn(BaseModel):
    """意图分类入参，与紧急度判定共用同一套判定内核。"""

    text: str = Field(..., description="故障描述，4—50 字")


class FaqIn(BaseModel):
    """FAQ 入参。问题允许口语化长句，上限放宽到 200 字。"""

    question: str = Field(..., description="用户问题，1—200 字")


class FeedbackIn(BaseModel):
    """人工改判回流。改判值由枚举约束，非法取值会落到 1001。"""

    ticket_id: str = Field(..., description="工单号，如 TK20261120-0001")
    text: str = Field(..., description="原描述")
    original_urgency: Urgency = Field(..., description="系统原判")
    corrected_urgency: Urgency = Field(..., description="人工改判值")
    operator_id: int = Field(..., description="操作人 ID")
    reason: Optional[str] = Field(None, description="改判原因，不超过 100 字")
