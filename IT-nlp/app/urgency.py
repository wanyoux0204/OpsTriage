"""紧急度判定内核。

职责：把一段报修描述变成“低/中/高”三档之一，并给出可解释的判定依据。
整条链路固定为五步，顺序不可调换：

    归一化 → 定档 → 处理否定 → 处理影响范围 → 组装结果

设计约束来自接口契约：
    规则编号是契约的一部分，改动编号等于改接口语义
    判定依据 basis 只保留五个键，不往外加字段
    判定耗时进 cost_ms，供后端判断是否触发了 3 秒降级
"""

import logging
import time
import unicodedata
from pathlib import Path

import yaml

from app.config import settings

# 三档的先后顺序，改这里会连带改掉升档降档的计算方式，别动
LEVELS = ("LOW", "MEDIUM", "HIGH")
LEVEL_INDEX = {name: i for i, name in enumerate(LEVELS)}

# 中文展示值。契约要求服务端映射，前端不自己翻译
URGENCY_ZH = {"HIGH": "高", "MEDIUM": "中", "LOW": "低"}

# 影响范围的中文名，只用于拼判定依据那句话
SCOPE_ZH = {
    "SINGLE": "单人",
    "MULTI": "多人",
    "TEAM": "团体",
    "ALL": "全员",
    "UNKNOWN": "未知",
}

# 词表固定放在同目录下。换位置要同步改这里，否则启动就报找不到词表
KEYWORDS_PATH = Path(__file__).with_name("keywords.yaml")

# 繁体转简体需要的映射表。当前留空，装了 opencc 再把转换接进来；
# 留空的影响是港台写法（“電腦”“顯示器”）匹配不上简体词条，会落到默认档
TRAD_TO_SIMP = {}

logger = logging.getLogger(__name__)


def _entry(word: str) -> dict:
    """把一个词条拆成“原词 + 匹配键”，原词用于回显，键用于比较。"""
    return {"word": word, "key": _normalize(word)}


def _normalize(text: str) -> str:
    """内部的归一化实现，词表键和正文都走这一个函数，保证两边标准一致。"""
    if not text:
        return ""
    # NFKC 会把全角字母数字标点折成半角，“１０分钟”才能和“10分钟”对上
    text = unicodedata.normalize("NFKC", text)
    # 连续空白压成一个后整体去掉，避免“C 盘”和“C盘”被当成两个词
    text = "".join(text.split())
    return text.lower()


def load_keywords(path: Path = KEYWORDS_PATH) -> dict:
    """读入词表，并预先算好匹配用的键。

    匹配用的是 key 而不是原词：key 做了空白压缩和小写化，
    这样“C盘满了”“VPN 断了”这类带空格、带大写的写法也能命中。
    """
    with open(path, encoding="utf-8") as fp:
        raw = yaml.safe_load(fp)

    if not raw or "tiers" not in raw:
        raise ValueError(f"词表格式不对，缺少 tiers：{path}")

    for tier in ("strong", "medium", "low"):
        raw["tiers"][tier] = [_entry(word) for word in raw["tiers"].get(tier, [])]

    for scope, words in raw["scope_words"].items():
        raw["scope_words"][scope] = [_entry(word) for word in words]

    raw["negation"] = [_entry(word) for word in raw.get("negation", [])]
    raw["resolved"] = [_entry(word) for word in raw.get("resolved", [])]
    raw["defer"] = [_entry(word) for word in raw.get("defer", [])]
    raw["out_of_scope"] = [_entry(word) for word in raw.get("out_of_scope", [])]

    # 意图词表与紧急度词表共用同一套归一化，键的算法必须一致，
    # 否则同一条描述在两个模块里会匹配出不同结果
    for code, words in raw.get("intent_words", {}).items():
        raw["intent_words"][code] = [_entry(word) for word in words]

    # 词表版本与 config 里的默认值不一致时只告警不阻断，
    # 联调阶段常常先改词表、后改配置，硬拦会让服务起不来
    if raw.get("version") != settings.keyword_version:
        logger.warning(
            "词表版本 %s 与 KEYWORD_VERSION %s 不一致，basis.keyword_version 会与 health 对不上",
            raw.get("version"), settings.keyword_version,
        )
    return raw


def normalize(text: str) -> str:
    """第 1 步：归一化。

    做三件事：全角转半角、去空白、转小写；繁体转简体挂在 TRAD_TO_SIMP 上，
    需要时把映射补进去即可。这一步只做字符层面的规整，不改语义，
    所以任何判错都不该先在这里找原因。
    """
    text = _normalize(text)
    if TRAD_TO_SIMP:
        text = "".join(TRAD_TO_SIMP.get(ch, ch) for ch in text)
    return text


def _overlaps(pos_a: int, len_a: int, pos_b: int, len_b: int) -> bool:
    """判断两段命中是否重叠，重叠时只保留长的那个。"""
    return pos_a < pos_b + len_b and pos_b < pos_a + len_a


def match_tier(text: str, data: dict, tiers=("strong", "medium", "low")) -> tuple:
    """第 2 步：定档。

    按 strong → medium → low 的顺序找，命中一档就停，后面的档不再看。
    这样“马上要开会”不会被同时算成时间词和高频故障词。
    返回档名与命中列表，命中列表的元素是“原词、位置、长度”。

    tiers 参数留给否定处理之后重扫用：强信号被判成假命中丢掉以后，
    要从 medium 重新找一遍，否则“不着急，但打印机卡纸”会丢掉卡纸这个真信号。
    """
    for tier in tiers:
        hits = []
        for item in data["tiers"][tier]:
            pos = text.find(item["key"])
            if pos < 0:
                continue
            # 同一条正文里同一个词可能出现多次，只记第一次，避免依据里重复
            hits.append((item["word"], pos, len(item["key"])))

        if not hits:
            continue

        # 长词优先：“开不了机”存在时不要同时保留“开不了”
        kept = []
        for word, pos, length in sorted(hits, key=lambda x: (-x[2], x[1])):
            if any(_overlaps(pos, length, k[1], k[2]) for k in kept):
                continue
            kept.append((word, pos, length))
        return tier, sorted(kept, key=lambda x: x[1])

    return None, []


def apply_negation(text: str, tier, hits: list, data: dict) -> tuple:
    """第 3 步的上半段：把落在否定短语内部的假命中丢掉。

    例如“不着急”里的“急”，“不紧急”里的“紧急”。
    这类词根本不是信号，留着会让响应里的 hit_words 出现一个不存在的依据。
    返回处理后的档名、命中列表与被丢弃的词。
    """
    if tier != "strong" or not hits:
        return tier, hits, []

    if not data["rules"].get("negation_removes_hit", True):
        return tier, hits, []

    dropped = []
    for item in list(hits):
        word, pos, _len = item
        for neg in data["negation"]:
            start = text.find(neg["key"])
            if start >= 0 and start <= pos < start + len(neg["key"]):
                dropped.append(word)
                hits.remove(item)
                break

    if not hits:
        return None, [], dropped

    return tier, hits, dropped


def negation_shift(text: str, tier, hits: list, data: dict) -> tuple:
    """第 3 步的下半段：判断剩余强信号要不要因前置否定而降档。

    只认“否定词在前、强信号在后、间距不超过窗口”这一种情形，
    所以“不急，但是马上要用”仍然判高——否定压不住后面那句更硬的诉求。
    返回要减掉的档数与参与降档的否定词。
    """
    if tier != "strong" or not hits:
        return 0, None

    window = data["rules"].get("negation_window", 3)
    for neg in data["negation"]:
        start = text.find(neg["key"])
        if start < 0:
            continue
        for _word, pos, _len in hits:
            gap = pos - start
            if 0 < gap <= window:
                return data["rules"].get("negation_drop", 1), neg["word"]
    return 0, None


def resolve_scope(text: str, given: str, data: dict) -> tuple:
    """第 4 步：确定影响范围。

    调用方明确传了范围就以调用方为准，传 UNKNOWN 才从文本里找。
    文本里的范围词要过边界检查，避免“我们组织了一次培训”被当成“我们组”。
    """
    if given and given != "UNKNOWN":
        return given, None

    exclude = data["rules"].get("scope_follow_exclude", [])
    for scope, words in data["scope_words"].items():
        for item in words:
            key = item["key"]
            start = 0
            while True:
                pos = text.find(key, start)
                if pos < 0:
                    break
                nxt = text[pos + len(key):pos + len(key) + 1]
                if nxt not in exclude:
                    return scope, item["word"]
                start = pos + 1

    return "UNKNOWN", None


def find_resolved(text: str, data: dict):
    """查已恢复描述：故障当前已经不存在了。

    和否定词分开处理是因为语义不同：否定词说的是“别催我”，
    已恢复说的是“问题已经没了”。前者只降一档，后者直接把整单压到低档，
    否则“蓝屏了，重启就好了”会一直卡在中档，处理人还得白跑一趟。
    """
    for item in data.get("resolved", []):
        pos = text.find(item["key"])
        if pos >= 0:
            return item["word"], pos
    return None, -1


def find_defer(text: str, data: dict):
    """查“明确可以等”描述：用户自己说不急、可稍后、先放着。

    和已恢复分开处理：已恢复是故障没了，defer 是故障还在但可以排队。
    两者都压到低档，但 defer 压不过强信号——用户先说“马上要用”，
    后面又补一句“暂时不影响”，仍然按时间压力处理，这是需求 P1-R03 的口径。
    """
    for item in data.get("defer", []):
        pos = text.find(item["key"])
        if pos >= 0:
            return item["word"], pos
    return None, -1


def _build_reason(tier, urgency, hits, scope, scope_word, neg_word, forced_by_scope,
                  resolved_word=None, defer_word=None) -> str:
    """拼一句能直接放到工单详情页时间线上的判定依据。

    句式按“命中什么 → 被什么修正 → 结论”三段走，前端详情页单行展示不需要截断。
    """
    parts = []
    if resolved_word:
        parts.append(f"命中已恢复描述“{resolved_word}”")
    elif defer_word:
        parts.append(f"命中可等待描述“{defer_word}”")
    elif hits:
        word = hits[0][0]
        if tier == "strong":
            parts.append(f"命中强信号词“{word}”")
        elif tier == "medium":
            parts.append(f"命中故障特征词“{word}”")
        else:
            parts.append(f"命中低优先词“{word}”")

    if neg_word:
        parts.append(f"前置否定“{neg_word}”降一档")

    if scope != "UNKNOWN":
        label = SCOPE_ZH.get(scope, scope)
        if scope_word:
            parts.append(f"影响范围为{label}（命中“{scope_word}”）")
        else:
            parts.append(f"影响范围为{label}")

    if forced_by_scope and neg_word:
        parts.append("范围优先，不参与降档")

    if not parts:
        parts.append("未命中任何特征词，按默认档处理")

    return "，".join(parts) + f"，判定为{URGENCY_ZH[urgency]}"


def decide(text: str, affected_scope: str = "UNKNOWN", data: dict = None) -> dict:
    """五步走完，产出可以直接塞进响应 data 的结果。

    返回字段与契约 §4.3 一一对应，这里不做裁剪，
    调用方拿到什么就回什么，免得两处各拼一遍字段对不上。
    """
    data = data or KEYWORDS
    started = time.perf_counter()

    cleaned = normalize(text)
    tier, hits = match_tier(cleaned, data)
    tier, hits, dropped = apply_negation(cleaned, tier, hits, data)

    # 强信号整条被判成假命中以后，medium、low 里可能还有真信号，
    # 例如“不着急，但打印机卡纸”，重扫一遍才不会把卡纸漏掉
    if tier is None and dropped:
        tier, hits = match_tier(cleaned, data, tiers=("medium", "low"))

    shift, neg_word = negation_shift(cleaned, tier, hits, data)
    scope, scope_word = resolve_scope(cleaned, affected_scope, data)
    resolved_word, _resolved_pos = find_resolved(cleaned, data)
    defer_word, _defer_pos = find_defer(cleaned, data)

    base = LEVEL_INDEX[{"strong": "HIGH", "medium": "MEDIUM", "low": "LOW"}.get(
        tier, data["rules"]["default_tier"])]
    base = max(0, base - shift)

    rule_ids = []
    if tier:
        rule_ids.append({"strong": "R-URG-STRONG", "medium": "R-URG-MED", "low": "R-URG-LOW"}[tier])
    if shift:
        rule_ids.append("R-NEG")

    # 已恢复直接压到低档。是否连影响范围一起压过去，由词表里的开关决定：
    # 默认压过去，因为“已经好了”是事实，“影响多少人”只是范围
    if resolved_word:
        rule_ids.append("R-RESOLVED")
        base = LEVEL_INDEX[data["rules"].get("resolved_to", "LOW")]

    # 明确可以等同样压到低档，但压不过强信号（“马上要用，暂时不影响”仍判高），
    # 也压不过影响范围（范围是客观事实，见下方 scope_promote）
    if defer_word and tier != "strong" and not resolved_word:
        rule_ids.append("R-DEFER")
        base = LEVEL_INDEX[data["rules"].get("defer_to", "LOW")]

    forced_by_scope = scope in data["rules"].get("scope_promote", [])
    if resolved_word and data["rules"].get("resolved_overrides_scope", True):
        forced_by_scope = False

    if forced_by_scope:
        rule_ids.append(f"R-SCOPE-{scope}")
        if data["rules"].get("scope_overrides_negation", True):
            base = LEVEL_INDEX["HIGH"]
        else:
            base = max(base, LEVEL_INDEX["HIGH"])

    if not tier and not forced_by_scope:
        rule_ids.append("R-DEFAULT")

    base = max(0, min(len(LEVELS) - 1, base))
    urgency = LEVELS[base]

    ordered = ([resolved_word] if resolved_word else []) + \
              ([defer_word] if defer_word else []) + \
              [word for word, _pos, _len in hits]
    seen, unique = set(), []
    for word in ordered:
        if word and word not in seen:
            seen.add(word)
            unique.append(word)
    keywords = unique[: data["rules"].get("max_hit_words", 5)]

    return {
        "urgency": urgency,
        "urgency_zh": URGENCY_ZH[urgency],
        "keywords": keywords,
        "source": "RULE",
        "basis": {
            "rule_ids": rule_ids,
            "hit_words": keywords,
            "scope": scope,
            "keyword_version": data.get("version", settings.keyword_version),
            "reason": _build_reason(tier, urgency, hits, scope, scope_word, neg_word,
                                    forced_by_scope, resolved_word, defer_word),
        },
        "cost_ms": int((time.perf_counter() - started) * 1000),
    }


KEYWORDS = load_keywords()
