"""意图分类的回归用例。

覆盖五类意图、未识别兜底、故障优先于咨询、以及网络与设备的平手取舍。
意图判错不会影响分派（分派看 CV 的四大类），但会污染统计，
所以这里锁的是“该判什么就判什么，判不出来就明说”。

运行方式：在 NLP服务V1.0 目录下执行 python -m pytest tests -q
"""

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.intent import INTENT_ZH, classify  # noqa: E402
from app.urgency import KEYWORDS  # noqa: E402

# 越界词集合：UNKNOWN 的命中词只允许来自这里，出现五类意图词说明是硬猜
OOS_WORDS = {item["word"] for item in KEYWORDS.get("out_of_scope", [])}

CASES = [
    ("整栋楼都断网了", "I02"),
    ("打印机卡纸了", "I01"),
    ("显示器黑屏了", "I01"),
    ("网线松了，插排没电", "I03"),
    ("报修后多久能来处理", "I04"),
    ("报修三天没人管，太差", "I05"),
    ("帮我订一张机票", "UNKNOWN"),
    ("怎么查看工单进度", "I04"),
    ("电脑连不上网", "I02"),
    ("键盘鼠标都没反应，还经常蓝屏", "I01"),
    ("请问打印机卡纸怎么办", "I01"),
    ("共享盘里昨天的文件打不开，提示没权限", "I02"),
    ("打印机墨盒的费用能不能报销", "UNKNOWN"),
    ("电脑想装个游戏，帮我看看配置够不够", "UNKNOWN"),
    ("换新笔记本要走什么流程，找谁签字", "I04"),
    ("这台打印机报修三次了，还是没修好", "I05"),
    ("上次报的插座问题一直没人来处理，现在又跳闸了", "I05"),
]


@pytest.mark.parametrize("text, expected", CASES)
def test_classify(text, expected):
    """逐条校验意图编码与中文名。"""
    result = classify(text)

    assert result["intent"] == expected, f"{text} 应判 {expected}，实际 {result['intent']}"
    assert result["intent_zh"] == INTENT_ZH[expected]
    assert result["cost_ms"] >= 0

    if expected == "UNKNOWN":
        # UNKNOWN 允许带越界命中词，例如“机票”“报销”，
        # 但不能带五类意图词，判不出来时不许硬猜
        assert all(word in OOS_WORDS for word in result["hit_words"])
    else:
        assert result["hit_words"], f"{text} 判成 {expected} 却没有命中词可解释"


def test_fault_beats_consultation():
    """描述里既有“请问”又有具体故障时，意图应归故障，不是咨询。"""
    result = classify("请问打印机卡纸怎么处理")
    assert result["intent"] == "I01"


def test_network_beats_device_on_tie():
    """设备与网络各命中一个词时，按平手顺序判网络。"""
    result = classify("电脑断网了")
    assert result["intent"] == "I02"


def test_unknown_table():
    """意图表必须覆盖契约里的全部编码，不能少 UNKNOWN。"""
    assert set(INTENT_ZH) == {"I01", "I02", "I03", "I04", "I05", "UNKNOWN"}
