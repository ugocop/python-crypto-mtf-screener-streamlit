"""Higher-timeframe trend, EMA50 pullback, RSI band, and volume spike.

Conditions read the latest closed bar of each timeframe. Indicators are causal.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from screener.config import Config
from screener.indicators import ema, rsi_wilder, volume_median_last


def _finite(value) -> bool:
    try:
        return value is not None and not isinstance(value, bool) and math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def trend_state(close, ema_now, ema_prev) -> str:
    """Bull when price is above a rising EMA200. Bear when price is below a falling EMA200."""
    if not (_finite(close) and _finite(ema_now) and _finite(ema_prev)):
        return "neutral"
    close_f = float(close)
    ema_f = float(ema_now)
    prev_f = float(ema_prev)
    if close_f > ema_f and ema_f > prev_f:
        return "bull"
    if close_f < ema_f and ema_f < prev_f:
        return "bear"
    return "neutral"


def pullback_long(low, close, ema_value) -> bool:
    """The bar dipped into the EMA and closed back above it."""
    if not (_finite(low) and _finite(close) and _finite(ema_value)):
        return False
    return float(low) <= float(ema_value) and float(close) > float(ema_value)


def pullback_short(high, close, ema_value) -> bool:
    """The bar rose into the EMA and closed back below it."""
    if not (_finite(high) and _finite(close) and _finite(ema_value)):
        return False
    return float(high) >= float(ema_value) and float(close) < float(ema_value)


def in_rsi_band(rsi_value, low: float, high: float) -> bool:
    """Same 40–60 band for long and short: a pullback that is neither stretched nor exhausted."""
    if not _finite(rsi_value):
        return False
    return float(low) <= float(rsi_value) <= float(high)


def is_volume_spike(volume, median, multiplier: float) -> bool:
    """True when volume is at least `multiplier` times the previous-bar median, including equality."""
    if not (_finite(volume) and _finite(median) and _finite(multiplier)):
        return False
    return float(volume) >= float(multiplier) * float(median)


def volume_ratio(volume, median) -> float:
    if not (_finite(volume) and _finite(median)):
        return float("nan")
    median_f = float(median)
    volume_f = float(volume)
    if median_f > 0:
        return volume_f / median_f
    if volume_f > 0:
        return float("inf")
    return 0.0


def _as_frame(bars) -> pd.DataFrame:
    if isinstance(bars, pd.DataFrame):
        return bars
    return pd.DataFrame(bars)


def evaluate_symbol(bars_by_tf: dict, config: Config) -> dict:
    """Evaluate the eight conditions on the latest closed bar of each timeframe.

    `bars_by_tf` maps 15m / 1h / 4h / 1D to a frame that is already closed at T
    and sorted oldest-first. The caller has already applied `min_bars`.
    """
    frames = {timeframe: _as_frame(bars) for timeframe, bars in bars_by_tf.items()}

    def latest_open(timeframe: str):
        frame = frames[timeframe]
        return pd.Timestamp(frame["open_time"].iloc[-1])

    def htf(timeframe: str) -> str:
        frame = frames[timeframe]
        close = frame["close"].to_numpy(dtype=np.float64)
        ema200 = ema(close, config.ema_htf_len)
        last = len(close) - 1
        earlier = last - config.slope_lookback
        if earlier < 0:
            return "neutral"
        return trend_state(close[last], ema200[last], ema200[earlier])

    def ltf(timeframe: str) -> dict:
        frame = frames[timeframe]
        close = frame["close"].to_numpy(dtype=np.float64)
        high = frame["high"].to_numpy(dtype=np.float64)
        low = frame["low"].to_numpy(dtype=np.float64)
        volume = frame["volume"].to_numpy(dtype=np.float64)
        ema50 = ema(close, config.ema_pullback_len)
        rsi = rsi_wilder(close, config.rsi_len)
        median = volume_median_last(volume, config.volume_median_len)
        last = len(close) - 1
        rsi_last = float(rsi[last])
        return {
            "pullback_long": pullback_long(low[last], close[last], ema50[last]),
            "pullback_short": pullback_short(high[last], close[last], ema50[last]),
            "rsi": rsi_last,
            "rsi_band": in_rsi_band(rsi_last, config.rsi_band_low, config.rsi_band_high),
            "volume_ratio": volume_ratio(volume[last], median),
            "volume_spike": is_volume_spike(volume[last], median, config.volume_mult),
        }

    slow_1h = ltf("1h")
    slow_15 = ltf("15m")
    return {
        "trend_1d": htf("1D"),
        "trend_4h": htf("4h"),
        "pullback_long_1h": slow_1h["pullback_long"],
        "pullback_short_1h": slow_1h["pullback_short"],
        "pullback_long_15m": slow_15["pullback_long"],
        "pullback_short_15m": slow_15["pullback_short"],
        "rsi_1h": slow_1h["rsi"],
        "rsi_15m": slow_15["rsi"],
        "rsi_band_1h": slow_1h["rsi_band"],
        "rsi_band_15m": slow_15["rsi_band"],
        "volume_ratio_1h": slow_1h["volume_ratio"],
        "volume_ratio_15m": slow_15["volume_ratio"],
        "volume_spike_1h": slow_1h["volume_spike"],
        "volume_spike_15m": slow_15["volume_spike"],
        "bar_open_time_15m": latest_open("15m"),
        "bar_open_time_1h": latest_open("1h"),
        "bar_open_time_4h": latest_open("4h"),
        "bar_open_time_1d": latest_open("1D"),
    }
