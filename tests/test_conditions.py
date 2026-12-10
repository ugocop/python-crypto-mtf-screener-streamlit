"""Synthetic cases for trend, pullback, RSI band edges, and the 1.5x volume spike."""

import numpy as np
import pandas as pd

from screener.conditions import (
    evaluate_symbol,
    in_rsi_band,
    is_volume_spike,
    pullback_long,
    pullback_short,
    trend_state,
)
from screener.config import load_config
from screener.indicators import volume_median


def test_trend_bull_bear_neutral():
    assert trend_state(110, 100, 90) == "bull"
    assert trend_state(90, 100, 110) == "bear"
    assert trend_state(110, 100, 100) == "neutral"
    assert trend_state(100, 100, 90) == "neutral"
    assert trend_state(90, 100, 90) == "neutral"


def test_pullback_long_and_short():
    assert pullback_long(low=99, close=101, ema_value=100) is True
    assert pullback_long(low=101, close=102, ema_value=100) is False
    assert pullback_long(low=99, close=100, ema_value=100) is False
    assert pullback_short(high=101, close=99, ema_value=100) is True
    assert pullback_short(high=99, close=98, ema_value=100) is False
    assert pullback_short(high=101, close=100, ema_value=100) is False


def test_rsi_band_edges_include_40_and_60():
    assert in_rsi_band(40, 40, 60) is True
    assert in_rsi_band(60, 40, 60) is True
    assert in_rsi_band(50, 40, 60) is True
    assert in_rsi_band(39.99, 40, 60) is False
    assert in_rsi_band(60.01, 40, 60) is False


def test_volume_spike_uses_previous_20_bars_and_includes_1_5x():
    previous = np.full(20, 10.0)
    exact = np.concatenate([previous, np.array([15.0])])
    median = volume_median(exact, 20)
    assert median[-1] == 10.0
    assert is_volume_spike(exact[-1], median[-1], 1.5) is True

    just_under = np.concatenate([previous, np.array([14.999])])
    median_under = volume_median(just_under, 20)
    assert is_volume_spike(just_under[-1], median_under[-1], 1.5) is False

    # A huge current bar must not change the median of the previous 20.
    huge = np.concatenate([previous, np.array([10_000.0])])
    assert volume_median(huge, 20)[-1] == 10.0


def _frame(close, high=None, low=None, volume=None, freq="h"):
    close = np.asarray(close, dtype=float)
    n = len(close)
    if high is None:
        high = close + 1
    if low is None:
        low = close - 1
    if volume is None:
        volume = np.full(n, 10.0)
    return pd.DataFrame(
        {
            "open_time": pd.date_range("2026-01-01", periods=n, freq=freq, tz="UTC"),
            "open": close,
            "high": np.asarray(high, dtype=float),
            "low": np.asarray(low, dtype=float),
            "close": close,
            "volume": np.asarray(volume, dtype=float),
        }
    )


def test_evaluate_symbol_trend_and_pullback_wiring():
    config = load_config()
    n = 260
    rising = np.arange(1, n + 1, dtype=float)
    falling = np.arange(n, 0, -1, dtype=float)
    flat = np.full(n, 100.0)

    bull = evaluate_symbol(
        {tf: _frame(rising, freq="D" if tf == "1D" else "h") for tf in ("15m", "1h", "4h", "1D")},
        config,
    )
    assert bull["trend_1d"] == "bull"
    assert bull["trend_4h"] == "bull"

    bear = evaluate_symbol(
        {tf: _frame(falling, freq="D" if tf == "1D" else "h") for tf in ("15m", "1h", "4h", "1D")},
        config,
    )
    assert bear["trend_1d"] == "bear"
    assert bear["trend_4h"] == "bear"

    neutral = evaluate_symbol(
        {tf: _frame(flat, freq="D" if tf == "1D" else "h") for tf in ("15m", "1h", "4h", "1D")},
        config,
    )
    assert neutral["trend_1d"] == "neutral"
    assert neutral["trend_4h"] == "neutral"

    pull = flat.copy()
    high = pull + 1
    low = pull - 1
    pull[-1] = 100.0001
    low[-1] = 100.0
    high[-1] = 101.0
    flagged = evaluate_symbol(
        {
            "1D": _frame(flat, freq="D"),
            "4h": _frame(flat, freq="4h"),
            "1h": _frame(pull, high=high, low=low, freq="h"),
            "15m": _frame(pull, high=high, low=low, freq="15min"),
        },
        config,
    )
    assert flagged["pullback_long_1h"] is True
    assert flagged["pullback_short_1h"] is False
    assert flagged["pullback_long_15m"] is True

    short_close = flat.copy()
    short_high = short_close + 1
    short_low = short_close - 1
    short_close[-1] = 99.999
    short_high[-1] = 100.0
    short_low[-1] = 99.0
    short_flags = evaluate_symbol(
        {
            "1D": _frame(flat, freq="D"),
            "4h": _frame(flat, freq="4h"),
            "1h": _frame(short_close, high=short_high, low=short_low, freq="h"),
            "15m": _frame(flat, freq="15min"),
        },
        config,
    )
    assert short_flags["pullback_short_1h"] is True
    assert short_flags["pullback_long_1h"] is False
