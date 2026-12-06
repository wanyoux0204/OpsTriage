"""紧急度规则内核的回归用例。

这 14 条覆盖全部判定路径：强信号、中信号、低信号、无命中兜底，
以及已恢复、否定、范围强制升档、全角归一化四类修正。
每条都锁死档位、规则编号、影响范围和命中词，改词表后跑一遍，
哪条被带偏一眼就能看到，不必靠人工复述。

运行方式：在 NLP服务V1.0 目录下执行 python -m pytest tests -q
"""

import copy
import sys
from pathlib import Path

import pytest

# 直接跑 pytest 时当前目录不一定会进 sys.path，这里补一刀，
# 保证 python -m pytest 和 pytest 两种调用方式都能 import app
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.urgency import KEYWORDS, decide  # noqa: E402

URGENCY_ZH = {"HIGH": "高", "MEDIUM": "中", "LOW": "低"}

# 用例表。字段依次是：描述文本、调用方传入的范围、期望档位、
# 必须出现的规则编号、期望最终范围、期望命中词、不得出现的规则编号
CASES = [
    (
        "整组电脑连不上共享盘，马上要开会用",
        "UNKNOWN",
        "HIGH",
        ["R-URG-STRONG", "R-SCOPE-TEAM"],
        "TEAM",
        ["马上"],
        [],
    ),
    (
        "我们全组都不急，就是打印机卡纸",
        "UNKNOWN",
        "HIGH",
        ["R-URG-MED", "R-SCOPE-TEAM"],
        "TEAM",
        ["不急", "卡纸"],
        [],
    ),
    (
        "显示器黑屏了，不着急，明天再看",
        "UNKNOWN",
        "LOW",
        ["R-URG-MED", "R-DEFER"],
        "UNKNOWN",
        ["不着急", "黑屏"],
        ["R-NEG"],
    ),
    (
        "电脑蓝屏了，重启就好了",
        "UNKNOWN",
        "LOW",
        ["R-URG-MED", "R-RESOLVED"],
        "UNKNOWN",
        ["重启就好了", "蓝屏"],
        [],
    ),
    (
        "全组断网了，重启路由后已经好了",
        "UNKNOWN",
        "LOW",
        ["R-RESOLVED"],
        "TEAM",
        ["已经好了", "断网"],
        ["R-SCOPE-TEAM"],
    ),
    (
        "打印机卡纸，已经修好了",
        "UNKNOWN",
        "LOW",
        ["R-URG-MED", "R-RESOLVED"],
        "UNKNOWN",
        ["修好了", "卡纸"],
        [],
    ),
    (
        "请问报修后多久能来处理",
        "UNKNOWN",
        "LOW",
        ["R-URG-LOW"],
        "UNKNOWN",
        ["请问", "多久"],
        [],
    ),
    (
        "屏幕偶尔闪一下，不影响使用",
        "UNKNOWN",
        "LOW",
        ["R-URG-LOW"],
        "UNKNOWN",
        ["不影响使用", "偶尔"],
        [],
    ),
    (
        "电脑冒烟了",
        "UNKNOWN",
        "HIGH",
        ["R-URG-STRONG"],
        "UNKNOWN",
        ["冒烟"],
        [],
    ),
    (
        "空调不制冷了，麻烦来看下",
        "UNKNOWN",
        "MEDIUM",
        ["R-DEFAULT"],
        "UNKNOWN",
        [],
        [],
    ),
    (
        "全公司都断网了，现在就要开会",
        "UNKNOWN",
        "HIGH",
        ["R-URG-STRONG", "R-SCOPE-ALL"],
        "ALL",
        ["现在就要"],
        [],
    ),
    (
        "１０分钟内要交报告，电脑开不了机",
        "UNKNOWN",
        "HIGH",
        ["R-URG-STRONG"],
        "UNKNOWN",
        ["分钟内"],
        [],
    ),
    (
        "打印机坏了",
        "TEAM",
        "HIGH",
        ["R-URG-MED", "R-SCOPE-TEAM"],
        "TEAM",
        ["坏了"],
        [],
    ),
    (
        "键盘鼠标都没反应",
        "SINGLE",
        "MEDIUM",
        ["R-URG-MED"],
        "SINGLE",
        ["没反应"],
        [],
    ),
    (
        "插排冒了点火花，现在不敢用了",
        "UNKNOWN",
        "HIGH",
        ["R-URG-STRONG"],
        "UNKNOWN",
        ["火花"],
        [],
    ),
    (
        "机箱后面有股焦味，摸着电源线发烫",
        "UNKNOWN",
        "HIGH",
        ["R-URG-STRONG"],
        "UNKNOWN",
        ["焦味", "发烫"],
        [],
    ),
    (
        "笔记本扬声器没声音，插耳机正常",
        "UNKNOWN",
        "MEDIUM",
        ["R-URG-MED"],
        "UNKNOWN",
        ["没声音"],
        [],
    ),
    (
        "键盘数字键打不出数字，其他键正常",
        "UNKNOWN",
        "LOW",
        ["R-URG-LOW"],
        "UNKNOWN",
        ["其他键正常"],
        [],
    ),
    (
        "不急，下周培训前弄好就行",
        "UNKNOWN",
        "LOW",
        ["R-URG-LOW", "R-DEFER"],
        "UNKNOWN",
        ["下周"],
        [],
    ),
    (
        "电脑每隔十几分钟就自动重启，活干不下去",
        "UNKNOWN",
        "HIGH",
        ["R-URG-STRONG"],
        "UNKNOWN",
        ["干不下去"],
        [],
    ),
    (
        "报修要多久才有人来看，已经等了一天",
        "UNKNOWN",
        "HIGH",
        ["R-URG-STRONG"],
        "UNKNOWN",
        ["等了一天"],
        [],
    ),
    (
        "部门共享盘打不开，六个人都没法取文件",
        "UNKNOWN",
        "HIGH",
        ["R-URG-MED", "R-SCOPE-MULTI"],
        "MULTI",
        ["共享盘", "打不开"],
        [],
    ),
]


@pytest.mark.parametrize("text, scope, urgency, rules, scope_out, keywords, absent", CASES)
def test_decide(text, scope, urgency, rules, scope_out, keywords, absent):
    """逐条校验判定结果，任一项不符即失败。"""
    result = decide(text, scope)

    assert result["urgency"] == urgency, f"{text} 档位应为 {urgency}"
    assert result["urgency_zh"] == URGENCY_ZH[urgency]
    assert result["source"] == "RULE"

    for rule in rules:
        assert rule in result["basis"]["rule_ids"], f"{text} 缺少规则 {rule}"
    for rule in absent:
        assert rule not in result["basis"]["rule_ids"], f"{text} 不应出现规则 {rule}"

    assert result["basis"]["scope"] == scope_out
    assert result["keywords"] == keywords
    assert result["basis"]["hit_words"] == keywords

    # 结构约束：basis 只能是这五个键，多一个后端解析就会对不上
    assert set(result["basis"]) == {"rule_ids", "hit_words", "scope", "keyword_version", "reason"}
    assert result["basis"]["keyword_version"] == KEYWORDS["version"]

    # 依据必须是可直接展示的一句中文，并以档位结论收尾
    assert result["basis"]["reason"].endswith(f"，判定为{URGENCY_ZH[urgency]}")

    # 命中词数量不超过契约规定的 5 个
    assert len(result["keywords"]) <= KEYWORDS["rules"]["max_hit_words"]
    # 规则判定的耗时上限是 100 ms，这里留足余量
    assert 0 <= result["cost_ms"] < 100


def test_resolved_overrides_scope_switch():
    """关掉“已恢复压过范围”后，全组断网即使已恢复也应回到高档。"""
    data = copy.deepcopy(KEYWORDS)
    data["rules"]["resolved_overrides_scope"] = False

    result = decide("全组断网了，重启路由后已经好了", "UNKNOWN", data)
    assert result["urgency"] == "HIGH"
    assert "R-SCOPE-TEAM" in result["basis"]["rule_ids"]


def test_negation_window():
    """否定词离强信号太远时不该降档，这句话的诉求比否定更强。"""
    result = decide("不急，但是马上要用")
    assert result["urgency"] == "HIGH"


def test_scope_boundary():
    """“我们组”后面紧跟“织”时不算范围词，避免把无关句判成团体受影响。"""
    result = decide("我们组织了一次培训，会议室投影仪不亮")
    assert result["basis"]["scope"] == "UNKNOWN"
    assert result["urgency"] == "MEDIUM"


def test_defer_lowers_medium():
    """用户明说“暂时不影响”，中档故障要降到低档，并记下 R-DEFER。"""
    result = decide("打印机卡纸，暂时不影响使用")
    assert result["urgency"] == "LOW"
    assert "R-DEFER" in result["basis"]["rule_ids"]


def test_defer_cannot_beat_scope():
    """可以等也压不过影响范围，全组受影响仍然判高。"""
    result = decide("全组打印机卡纸，暂时不影响使用")
    assert result["urgency"] == "HIGH"
    assert "R-SCOPE-TEAM" in result["basis"]["rule_ids"]
