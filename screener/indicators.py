"""EMA (SMA seed), Wilder RSI, and previous-bar volume median.

Every series is walked forward one bar at a time. Nothing reads a future index
and nothing uses a centred window.
"""

from __future__ import annotations

import numpy as np


def ema(values, length: int) -> np.ndarray:
    """EMA with alpha = 2 / (n + 1) and an SMA seed at index n - 1.

    Values before n - 1 are undefined (NaN).
    """
    series = np.asarray(values, dtype=np.float64)
    out = np.full(series.shape[0], np.nan, dtype=np.float64)
    if length <= 0 or series.shape[0] < length:
        return out
    alpha = 2.0 / (length + 1.0)
    seed = float(np.mean(series[:length]))
    out[length - 1] = seed
    previous = seed
    for index in range(length, series.shape[0]):
        previous = alpha * float(series[index]) + (1.0 - alpha) * previous
        out[index] = previous
    return out


def _rsi_from_averages(avg_gain: float, avg_loss: float) -> float:
    if avg_gain == 0.0 and avg_loss == 0.0:
        return 50.0
    if avg_loss == 0.0:
        return 100.0
    return 100.0 - (100.0 / (1.0 + (avg_gain / avg_loss)))


def rsi_wilder(close, length: int) -> np.ndarray:
    """Wilder RSI. The seed is the SMA of the first `length` close-to-close changes.

    The first defined value sits on the bar of that last seed change (index `length`).
    Later bars use (prev * (n - 1) + current) / n. Undefined before index `length`.
    """
    series = np.asarray(close, dtype=np.float64)
    out = np.full(series.shape[0], np.nan, dtype=np.float64)
    if length <= 0 or series.shape[0] < length + 1:
        return out
    change = np.diff(series)
    gain = np.maximum(change, 0.0)
    loss = np.maximum(-change, 0.0)
    avg_gain = float(np.mean(gain[:length]))
    avg_loss = float(np.mean(loss[:length]))
    out[length] = _rsi_from_averages(avg_gain, avg_loss)
    for index in range(length, gain.shape[0]):
        avg_gain = (avg_gain * (length - 1) + float(gain[index])) / length
        avg_loss = (avg_loss * (length - 1) + float(loss[index])) / length
        out[index + 1] = _rsi_from_averages(avg_gain, avg_loss)
    return out


def volume_median(volume, length: int) -> np.ndarray:
    """Median of the `length` bars strictly before i. Bar i is not included.

    Even windows use the average of the two middle sorted values. Undefined for i < length.
    """
    series = np.asarray(volume, dtype=np.float64)
    out = np.full(series.shape[0], np.nan, dtype=np.float64)
    if length <= 0:
        return out
    for index in range(length, series.shape[0]):
        out[index] = float(np.median(series[index - length : index]))
    return out


def volume_median_last(volume, length: int) -> float:
    """Median of the `length` bars before the last bar. The last bar is not included."""
    series = np.asarray(volume, dtype=np.float64)
    last = int(series.shape[0]) - 1
    if length <= 0 or last < length:
        return float("nan")
    return float(np.median(series[last - length : last]))
