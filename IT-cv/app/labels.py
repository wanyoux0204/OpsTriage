"""类别口径：8 个细标签、4 个大类、部门映射。

口径来源：
- 《系统概要设计说明书》4.2 状态与枚举口径：细标签取 SYSTEM_CRASH、APP_ERROR、
  NETWORK、PRINTER、DISK、ACCOUNT、HARDWARE、OTHER 八个常量；
  大类取 DEVICE、NETWORK、ENVIRONMENT、OTHER。
- 《人工智能综合项目实训指导书》2.3 项目一：识别类别为设备/网络/环境/其他，
  分派规则为 设备→设备科、网络→信息中心、环境→后勤保障部、其他→综合办公室。

顺序说明：LABELS 的下标即模型输出向量的下标，训练、导出、推理三处必须完全一致，
任何调整都要重新训练并更新 models/model_meta.json。
"""

# 细标签（模型输出顺序，不可随意调整）
LABELS = [
    "SYSTEM_CRASH",
    "APP_ERROR",
    "NETWORK",
    "PRINTER",
    "DISK",
    "ACCOUNT",
    "HARDWARE",
    "OTHER",
]

# 细标签中文名
LABEL_ZH = {
    "SYSTEM_CRASH": "系统崩溃",
    "APP_ERROR": "应用报错",
    "NETWORK": "网络故障",
    "PRINTER": "打印故障",
    "DISK": "磁盘故障",
    "ACCOUNT": "账号异常",
    "HARDWARE": "硬件故障",
    "OTHER": "其他/非故障",
}

# 细标签 → 大类（写入工单 ticket.label_sub 与大类 category_major）
# 说明：屏幕截图只能判断“设备侧/网络侧/非故障”，环境设施类故障（照明、水电、
# 家具）无法从截图判别，因此 ENVIRONMENT 不由模型输出，由报修人手选或描述补充。
LABEL_TO_MAJOR = {
    "SYSTEM_CRASH": "DEVICE",
    "APP_ERROR": "DEVICE",
    "NETWORK": "NETWORK",
    "PRINTER": "DEVICE",
    "DISK": "DEVICE",
    "ACCOUNT": "OTHER",
    "HARDWARE": "DEVICE",
    "OTHER": "OTHER",
}

# 大类中文名
MAJOR_ZH = {
    "DEVICE": "设备故障",
    "NETWORK": "网络故障",
    "ENVIRONMENT": "环境设施",
    "OTHER": "其他",
}

# 大类 → 分派部门（P1-R04 自动分派）
MAJOR_TO_DEPT = {
    "DEVICE": "设备科",
    "NETWORK": "信息中心",
    "ENVIRONMENT": "后勤保障部",
    "OTHER": "综合办公室",
}

# 非故障标签（分支 C：归入“其他”大类转值班网管，不计入识别准确率）
NON_FAULT_LABEL = "OTHER"

# 复核状态（写入 cv_result.review_status）
REVIEW_NONE = "NONE"
REVIEW_LOW_CONFIDENCE = "LOW_CONFIDENCE"
REVIEW_CORRECTED = "CORRECTED"

# 判定出口（对应概要设计表 4 的四个分支）
DECISION_AUTO = "AUTO_ACCEPT"      # A 有结果·可信
DECISION_CONFIRM = "WAIT_CONFIRM"  # B 有结果·低可信
DECISION_NON_FAULT = "NON_FAULT"   # C 有结果·无关
DECISION_DEGRADED = "DEGRADED"     # D 无结果（由调用方在超时/异常时使用）


def major_of(label: str) -> str:
    """细标签转大类；未知标签按 OTHER 处理，保证下游分派不中断。"""
    return LABEL_TO_MAJOR.get(label, "OTHER")


def zh_of(label: str) -> str:
    return LABEL_ZH.get(label, label)


def dept_of_major(major: str) -> str:
    return MAJOR_TO_DEPT.get(major, MAJOR_TO_DEPT["OTHER"])
