"""意图分类内核。

职责：把描述文本归到 I01—I05 中的某一类，归不进去就返回 UNKNOWN。
判定只做三件事，刻意保持简单：

    找各类的命中词 → 投诉类优先 → 其余按命中数量取最多，平手时按网络、设备、环境排

理由：意图只用于详情页展示与统计，分派由 CV 的四个大类决定。
意图判错不会把工单送到错的部门，但会污染统计，所以宁可返回 UNKNOWN，
也不硬猜——指导书用例里“帮我订一张机票”就该落到未识别。
"""

import time

from app.urgency import KEYWORDS, normalize

# 编码与中文名。I03 在原需求里叫“环境设施”，
# 按评审结论收窄为“环境与配套”，只收供电、线缆、工位、机柜这类配套问题
INTENT_ZH = {
    "I01": "设备报修",
    "I02": "网络故障",
    "I03": "环境与配套",
    "I04": "咨询询问",
    "I05": "投诉建议",
    "UNKNOWN": "未识别",
}

# 故障三类的平手顺序：网络优先，其次设备，最后环境。
# 依据是“电脑连不上网”这种描述里，主要矛盾在网络，不是电脑本身
FAULT_ORDER = ("I02", "I01", "I03")


def _hits_of(text: str, entries: list) -> list:
    """在归一化后的文本里找某个意图的全部命中词，重叠时只留长的那个。"""
    found = []
    for item in entries:
        pos = text.find(item["key"])
        if pos >= 0:
            found.append((item["word"], pos, len(item["key"])))

    kept = []
    for word, pos, length in sorted(found, key=lambda x: (-x[2], x[1])):
        if any(pos < k[1] + k[2] and k[1] < pos + length for k in kept):
            continue
        kept.append((word, pos, length))
    return sorted(kept, key=lambda x: x[1])


def classify(text: str, data: dict = None) -> dict:
    """给出意图编码、中文名与命中词。"""
    data = data or KEYWORDS
    started = time.perf_counter()

    cleaned = normalize(text)
    words = data.get("intent_words", {})

    # 越界请求先拦：报销、人事、行政、采购这类单子即便带着“电脑”“打印机”，
    # 也不该被设备词硬接成 I01。判定优先级高于投诉，避免“报销太慢，我要投诉”被归到 I05
    blocked = [item["word"] for item in data.get("out_of_scope", []) if item["key"] in cleaned]
    if blocked:
        return {
            "intent": "UNKNOWN",
            "intent_zh": INTENT_ZH["UNKNOWN"],
            "hit_words": blocked,
            "cost_ms": int((time.perf_counter() - started) * 1000),
        }

    hits = {code: _hits_of(cleaned, entries) for code, entries in words.items()}

    # 投诉最优先：一条描述里既有故障词又有“太差”，说明用户真正想表达的是不满，
    # 但它同时仍然是有效报修，所以紧急度照常判，只是意图归到投诉
    if hits.get("I05"):
        chosen = "I05"
    else:
        scored = [(code, len(hits.get(code, []))) for code in FAULT_ORDER]
        scored = [(code, n) for code, n in scored if n]
        best = max((n for _code, n in scored), default=0)

        # 咨询压过设备名词：问流程、问时效的句子里往往只带一个设备名，
        # 这类按标注规则第 3 节的边界表归 I04，不归故障。
        # 只有咨询词数量严格多于故障词时才翻转，避免“请问打印机卡纸怎么办”被误判成咨询
        consult = len(hits.get("I04", []))
        if consult and consult > best:
            chosen = "I04"
        elif scored:
            chosen = next(code for code in FAULT_ORDER if len(hits.get(code, [])) == best)
        elif hits.get("I04"):
            chosen = "I04"
        else:
            chosen = "UNKNOWN"

    return {
        "intent": chosen,
        "intent_zh": INTENT_ZH[chosen],
        "hit_words": [word for word, _pos, _len in hits.get(chosen, [])],
        "cost_ms": int((time.perf_counter() - started) * 1000),
    }
