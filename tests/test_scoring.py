"""Scores, grade boundaries, and ranking."""

import pandas as pd

from screener.config import load_config
from screener.scoring import grade_for, qualifies_for_alert, rank_results, score_symbol


def _flags(**overrides):
    flags = {
        "trend_1d": "neutral",
        "trend_4h": "neutral",
        "pullback_long_1h": False,
        "pullback_short_1h": False,
        "pullback_long_15m": False,
        "pullback_short_15m": False,
        "rsi_band_1h": False,
        "rsi_band_15m": False,
        "volume_spike_1h": False,
        "volume_spike_15m": False,
    }
    flags.update(overrides)
    return flags


def test_all_long_conditions_score_100_grade_a():
    config = load_config()
    scored = score_symbol(
        _flags(
            trend_1d="bull",
            trend_4h="bull",
            pullback_long_1h=True,
            pullback_long_15m=True,
            rsi_band_1h=True,
            rsi_band_15m=True,
            volume_spike_1h=True,
            volume_spike_15m=True,
        ),
        config,
    )
    assert scored["long_score"] == 100
    # RSI band and volume spike score on both sides, so the short side still
    # receives 10 + 5 + 10 + 10 while the trend and pullback points stay on long.
    assert scored["short_score"] == 35
    assert scored["grade"] == "A"
    assert scored["side"] == "long"
    assert scored["long_grade"] == "A"


def test_two_htf_trends_only_score_40_grade_c():
    config = load_config()
    scored = score_symbol(_flags(trend_1d="bull", trend_4h="bull"), config)
    assert scored["long_score"] == 40
    assert scored["grade"] == "C"
    assert scored["side"] == "long"
    assert scored["long_grade"] == "C"


def test_grade_a_requires_both_htf():
    config = load_config()
    scored = score_symbol(
        _flags(
            trend_1d="bull",
            trend_4h="neutral",
            pullback_long_1h=True,
            pullback_long_15m=True,
            rsi_band_1h=True,
            rsi_band_15m=True,
            volume_spike_1h=True,
            volume_spike_15m=True,
        ),
        config,
    )
    # 20 + 15 + 10 + 10 + 5 + 10 + 10 = 80, but 4h does not agree, so not A.
    assert scored["long_score"] == 80
    assert scored["grade"] == "B"
    assert scored["long_grade"] == "B"


def test_grade_boundaries_75_55_35():
    config = load_config()
    assert grade_for(75, True, config) == "A"
    assert grade_for(75, False, config) == "B"
    assert grade_for(74, True, config) == "B"
    assert grade_for(55, True, config) == "B"
    assert grade_for(54, True, config) == "C"
    assert grade_for(35, False, config) == "C"
    assert grade_for(34, True, config) == ""

    at_75 = score_symbol(
        _flags(
            trend_1d="bull",
            trend_4h="bull",
            pullback_long_1h=True,
            pullback_long_15m=True,
            rsi_band_1h=True,
        ),
        config,
    )
    assert at_75["long_score"] == 75
    assert at_75["grade"] == "A"

    at_55 = score_symbol(
        _flags(trend_1d="bull", trend_4h="bull", rsi_band_1h=True, rsi_band_15m=True),
        config,
    )
    assert at_55["long_score"] == 55
    assert at_55["grade"] == "B"

    at_35 = score_symbol(_flags(trend_1d="bull", pullback_long_1h=True), config)
    assert at_35["long_score"] == 35
    assert at_35["grade"] == "C"

    below = score_symbol(_flags(trend_1d="bull", pullback_long_15m=True), config)
    assert below["long_score"] == 30
    assert below["grade"] == ""


def test_alert_rule_requires_grade_a_and_a_pullback():
    config = load_config()
    assert config.alert_min_grade == "A"
    assert config.alert_require_pullback is True

    no_pullback_flags = _flags(
        trend_1d="bull",
        trend_4h="bull",
        rsi_band_1h=True,
        rsi_band_15m=True,
        volume_spike_1h=True,
        volume_spike_15m=True,
    )
    no_pullback = score_symbol(no_pullback_flags, config)
    assert no_pullback["grade"] == "A"
    assert no_pullback["long_score"] == 75
    assert qualifies_for_alert(no_pullback, config) is False

    with_1h = score_symbol({**no_pullback_flags, "pullback_long_1h": True}, config)
    assert with_1h["grade"] == "A"
    assert with_1h["pullback_1h"] == "yes"
    assert qualifies_for_alert(with_1h, config) is True

    with_15m = score_symbol({**no_pullback_flags, "pullback_long_15m": True}, config)
    assert with_15m["grade"] == "A"
    assert with_15m["pullback_15m"] == "yes"
    assert qualifies_for_alert(with_15m, config) is True

    grade_b = score_symbol(_flags(trend_1d="bull", trend_4h="bull", pullback_long_1h=True), config)
    assert grade_b["grade"] == "B"
    assert grade_b["pullback_1h"] == "yes"
    assert qualifies_for_alert(grade_b, config) is False


def test_rank_order_grade_then_score_then_volume_then_symbol():
    frame = pd.DataFrame(
        [
            {"symbol": "AAA", "grade": "B", "score": 90, "quote_volume_24h": 10},
            {"symbol": "BBB", "grade": "A", "score": 80, "quote_volume_24h": 5},
            {"symbol": "CCC", "grade": "A", "score": 80, "quote_volume_24h": 50},
            {"symbol": "DDD", "grade": "C", "score": 40, "quote_volume_24h": 1},
            {"symbol": "EEE", "grade": "", "score": 99, "quote_volume_24h": 100},
            {"symbol": "FFF", "grade": "A", "score": 80, "quote_volume_24h": 50},
            {"symbol": "GGG", "grade": "", "score": None, "quote_volume_24h": 1000},
        ]
    )
    ranked = rank_results(frame)
    assert ranked["symbol"].tolist() == ["CCC", "FFF", "BBB", "AAA", "DDD", "EEE", "GGG"]
    assert ranked["rank"].tolist() == [1, 2, 3, 4, 5, 6, 7]
