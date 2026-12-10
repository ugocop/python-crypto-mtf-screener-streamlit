"""Long and short scores, grades, the side shown in the table, and rank.

Weights are fixed. Nothing here is fitted to outcomes.
"""

from __future__ import annotations

import pandas as pd

from screener.config import Config

POINT_FIELDS = (
    ("1D trend", "htf_1d"),
    ("4h trend", "htf_4h"),
    ("1h EMA50 pullback", "pullback_1h"),
    ("15m EMA50 pullback", "pullback_15m"),
    ("1h RSI14 band", "rsi_1h"),
    ("15m RSI14 band", "rsi_15m"),
    ("1h volume spike", "volume_1h"),
    ("15m volume spike", "volume_15m"),
)

_GRADE_ORDER = {"A": 0, "B": 1, "C": 2}


def grade_for(score: float, htf_agrees: bool, config: Config) -> str:
    """A needs the score and both higher timeframes. B and C are score bands below that."""
    if score >= config.grade_a_min and htf_agrees:
        return "A"
    if score >= config.grade_b_min:
        return "B"
    if score >= config.grade_c_min:
        return "C"
    return ""


def _yes(flag: bool) -> str:
    return "yes" if flag else "no"


def score_symbol(flags: dict, config: Config) -> dict:
    weights = config.weights
    long_points = {
        "htf_1d": weights["htf_1d"] if flags["trend_1d"] == "bull" else 0.0,
        "htf_4h": weights["htf_4h"] if flags["trend_4h"] == "bull" else 0.0,
        "pullback_1h": weights["pullback_1h"] if flags["pullback_long_1h"] else 0.0,
        "pullback_15m": weights["pullback_15m"] if flags["pullback_long_15m"] else 0.0,
        "rsi_1h": weights["rsi_1h"] if flags["rsi_band_1h"] else 0.0,
        "rsi_15m": weights["rsi_15m"] if flags["rsi_band_15m"] else 0.0,
        "volume_1h": weights["volume_1h"] if flags["volume_spike_1h"] else 0.0,
        "volume_15m": weights["volume_15m"] if flags["volume_spike_15m"] else 0.0,
    }
    short_points = {
        "htf_1d": weights["htf_1d"] if flags["trend_1d"] == "bear" else 0.0,
        "htf_4h": weights["htf_4h"] if flags["trend_4h"] == "bear" else 0.0,
        "pullback_1h": weights["pullback_1h"] if flags["pullback_short_1h"] else 0.0,
        "pullback_15m": weights["pullback_15m"] if flags["pullback_short_15m"] else 0.0,
        "rsi_1h": weights["rsi_1h"] if flags["rsi_band_1h"] else 0.0,
        "rsi_15m": weights["rsi_15m"] if flags["rsi_band_15m"] else 0.0,
        "volume_1h": weights["volume_1h"] if flags["volume_spike_1h"] else 0.0,
        "volume_15m": weights["volume_15m"] if flags["volume_spike_15m"] else 0.0,
    }
    long_score = float(sum(long_points.values()))
    short_score = float(sum(short_points.values()))
    long_agrees = flags["trend_1d"] == "bull" and flags["trend_4h"] == "bull"
    short_agrees = flags["trend_1d"] == "bear" and flags["trend_4h"] == "bear"
    long_grade = grade_for(long_score, long_agrees, config)
    short_grade = grade_for(short_score, short_agrees, config)

    if long_score > short_score:
        side = "long"
    elif short_score > long_score:
        side = "short"
    elif long_agrees:
        side = "long"
    elif short_agrees:
        side = "short"
    else:
        side = "none"

    if side == "long":
        grade = long_grade
        score = long_score
        pullback_1h = _yes(flags["pullback_long_1h"])
        pullback_15m = _yes(flags["pullback_long_15m"])
    elif side == "short":
        grade = short_grade
        score = short_score
        pullback_1h = _yes(flags["pullback_short_1h"])
        pullback_15m = _yes(flags["pullback_short_15m"])
    else:
        grade = ""
        score = long_score
        pullback_1h = "no"
        pullback_15m = "no"

    return {
        "long_score": long_score,
        "short_score": short_score,
        "long_grade": long_grade,
        "short_grade": short_grade,
        "side": side,
        "grade": grade,
        "score": score,
        "points_long": long_points,
        "points_short": short_points,
        "pullback_1h": pullback_1h,
        "pullback_15m": pullback_15m,
    }


_GRADE_RANK = {"A": 3, "B": 2, "C": 1}


def qualifies_for_alert(scored: dict, config: Config) -> bool:
    """Shown side meets alert_rule. Grades on the table are unchanged.

    require_pullback means the EMA50 pullback scored on 1h or 15m (or both)
    for the side that is shown.
    """
    if scored.get("side") not in ("long", "short"):
        return False
    grade = scored.get("grade") or ""
    if _GRADE_RANK.get(grade, 0) < _GRADE_RANK.get(config.alert_min_grade, 0):
        return False
    if config.alert_require_pullback:
        if scored.get("pullback_1h") != "yes" and scored.get("pullback_15m") != "yes":
            return False
    return True


def rank_results(frame: pd.DataFrame) -> pd.DataFrame:
    """Grade A, then B, then C, then blank. Inside a grade: score, 24h quote volume, symbol."""
    ranked = frame.copy()
    ranked["_grade_ord"] = ranked["grade"].map(_GRADE_ORDER).fillna(3).astype(int)
    ranked["_score_sort"] = pd.to_numeric(ranked["score"], errors="coerce")
    ranked["_volume_sort"] = pd.to_numeric(ranked["quote_volume_24h"], errors="coerce").fillna(0.0)
    ranked = ranked.sort_values(
        ["_grade_ord", "_score_sort", "_volume_sort", "symbol"],
        ascending=[True, False, False, True],
        na_position="last",
        kind="mergesort",
    )
    ranked = ranked.drop(columns=["_grade_ord", "_score_sort", "_volume_sort"]).reset_index(drop=True)
    ranked.insert(0, "rank", range(1, len(ranked) + 1))
    return ranked


def condition_lines(flags: dict, scored: dict) -> list[str]:
    """Eight conditions with the points each side earned."""
    lines = []
    trend_text = {
        "htf_1d": flags["trend_1d"],
        "htf_4h": flags["trend_4h"],
    }
    for label, key in POINT_FIELDS:
        long_pts = scored["points_long"][key]
        short_pts = scored["points_short"][key]
        if key in trend_text:
            detail = trend_text[key]
            lines.append(f"{label} ({detail}): long {long_pts:.0f} / short {short_pts:.0f}")
        else:
            lines.append(f"{label}: long {long_pts:.0f} / short {short_pts:.0f}")
    lines.append(
        f"Total: long {scored['long_score']:.0f} / short {scored['short_score']:.0f}"
    )
    return lines
