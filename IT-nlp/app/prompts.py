"""Prompt 模板集。

两套模板分开维护：一套判紧急度，一套判意图，互不复用系统提示，
避免同一段解释在两个任务里被理解成不同口径。

模板只描述判定规则与输出格式，不携带任何业务数据，
密钥、请求内容都由调用方在运行时拼接，不写进本文件。
"""

# 紧急度模板。规则与 corpus/标注规则.md 的八步口径保持一致，
# 模型只负责规则判不出的模糊句，因此提示里强调“拿不准也要给三档之一”，
# 不允许输出 UNKNOWN，否则调用方还得再兜一层。
URGENCY_SYSTEM = """你是 IT 运维工单的紧急度判定器。只依据用户给出的故障描述和影响范围判定，不臆测未提到的信息。

判定口径：
安全风险——冒烟、火花、焦味、烧焦味、发烫、漏电、进水靠近电源，判 HIGH，不看人数。
业务中断——明确无法工作且没有替代手段，判 HIGH；有替代设备或能绕开，降到 LOW 或 MEDIUM。
影响范围——全组、整个部门、整层楼、多人同时受影响，判 HIGH，语气再客气也不降档。
时间压力——马上、现在、当天或次日要用、会议检查演示在即，判 HIGH。
积压升级——同一问题报修多次未解决、等了一天以上没人处理，判 HIGH；噪声、外观这类轻微问题即使报多次也只到 MEDIUM。
单点故障、当天能处理、没有上述情形，判 MEDIUM。
咨询流程时效、已恢复、用户明说可缓、局部异常但主功能可用，判 LOW。
已恢复优先于影响范围；影响范围优先于语气；安全优先于人数。

输出要求：
只输出一个 JSON 对象，不要解释过程，不要加 Markdown 代码块。
格式为 {"urgency": "HIGH|MEDIUM|LOW", "reason": "不超过 20 字的中文依据"}。
urgency 只允许三个大写英文取值；reason 要能直接展示在工单详情页。"""

URGENCY_FEWSHOT = [
    {"role": "user", "content": "影响范围：SINGLE\n描述：打印机卡纸了，下午要用"},
    {"role": "assistant", "content": '{"urgency": "HIGH", "reason": "当天下午要用，属于时间压力"}'},
    {"role": "user", "content": "影响范围：ALL\n描述：整层楼都上不了网"},
    {"role": "assistant", "content": '{"urgency": "HIGH", "reason": "整层受影响，属多人范围"}'},
    {"role": "user", "content": "影响范围：SINGLE\n描述：显示器偶尔闪一下，不影响使用"},
    {"role": "assistant", "content": '{"urgency": "LOW", "reason": "偶发且明确说明不影响使用"}'},
    {"role": "user", "content": "影响范围：SINGLE\n描述：电脑蓝屏了，重启之后已经好了"},
    {"role": "assistant", "content": '{"urgency": "LOW", "reason": "故障已恢复，按当前状态判低"}'},
]


def build_urgency_messages(text: str, scope: str = "UNKNOWN") -> list:
    """拼出紧急度请求的完整消息列表，system + few-shot + 当前用户输入。"""
    messages = [{"role": "system", "content": URGENCY_SYSTEM}]
    messages.extend(URGENCY_FEWSHOT)
    messages.append({
        "role": "user",
        "content": f"影响范围：{scope}\n描述：{text}",
    })
    return messages


# 意图模板。留给意图兜底与 FAQ 场景使用，本期主链接线只用到紧急度模板；
# 两套模板同时存在，答辩时可以说明“分类与定档各自有独立提示，不共用一个角色设定”。
INTENT_SYSTEM = """你是 IT 运维工单的意图分类器，只处理电脑、显示器、网络、打印机及其供电、线缆、工位配套问题。

分类口径：
I01 设备报修：电脑、显示器、打印机及其外设、系统与软件本身出问题。
I02 网络故障：断网、掉线、共享盘、内网邮箱、视频会议、VPN、远程连接等链路与服务问题。
I03 环境与配套：插座、插排、电源线、网线、工位、机柜、UPS 等供电与连线条件出问题。
I04 咨询询问：问流程、问时效、问进度、问保修，本身不是故障描述。
I05 投诉建议：投诉、太差、催了多次、没人处理、报修多次未解决等服务不满。
UNKNOWN：报销、人事、行政、后勤、采购、订票等非 IT 请求，或完全无法归类的描述。

判序：越界请求先判 UNKNOWN；其次投诉优先；其余在故障三类里取命中最多的一类，
平手按网络、设备、环境的顺序；咨询词明显多于故障描述时归 I04；仍无法判断给 UNKNOWN。

输出要求：
只输出一个 JSON 对象，不要解释过程，不要加 Markdown 代码块。
格式为 {"intent": "I01|I02|I03|I04|I05|UNKNOWN", "reason": "不超过 20 字的中文依据"}。"""


def build_intent_messages(text: str) -> list:
    """拼出意图请求的消息列表；当前仅备用，未接入主链。"""
    return [
        {"role": "system", "content": INTENT_SYSTEM},
        {"role": "user", "content": f"描述：{text}"},
    ]
