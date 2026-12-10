"""Independent plain-Python indicators vs the screener on 5 snapshot symbols."""

from pathlib import Path

import pandas as pd

from screener import REPO_ROOT, TIMEFRAMES
from screener.indicators import ema, rsi_wilder, volume_median, volume_median_last

OUT = REPO_ROOT / "docs" / "hand_check_sample.csv"


def _ref_ema(values, length: int):
    series = [float(value) for value in values]
    out = [None] * len(series)
    if len(series) < length:
        return out
    alpha = 2.0 / (length + 1.0)
    seed = sum(series[:length]) / length
    out[length - 1] = seed
    previous = seed
    for index in range(length, len(series)):
        previous = alpha * series[index] + (1.0 - alpha) * previous
        out[index] = previous
    return out


def _ref_rsi(close, length: int):
    series = [float(value) for value in close]
    out = [None] * len(series)
    if len(series) < length + 1:
        return out
    changes = [series[index] - series[index - 1] for index in range(1, len(series))]
    gains = [change if change > 0 else 0.0 for change in changes]
    losses = [-change if change < 0 else 0.0 for change in changes]
    avg_gain = sum(gains[:length]) / length
    avg_loss = sum(losses[:length]) / length

    def rsi(avg_g, avg_l):
        if avg_g == 0.0 and avg_l == 0.0:
            return 50.0
        if avg_l == 0.0:
            return 100.0
        return 100.0 - (100.0 / (1.0 + avg_g / avg_l))

    out[length] = rsi(avg_gain, avg_loss)
    for index in range(length, len(gains)):
        avg_gain = (avg_gain * (length - 1) + gains[index]) / length
        avg_loss = (avg_loss * (length - 1) + losses[index]) / length
        out[index + 1] = rsi(avg_gain, avg_loss)
    return out


def _ref_median(volume, length: int, index: int) -> float:
    window = sorted(float(value) for value in volume[index - length : index])
    mid = len(window) // 2
    if len(window) % 2:
        return window[mid]
    return (window[mid - 1] + window[mid]) / 2.0


def _close_enough(got, expected) -> bool:
    if expected == 0:
        return abs(got) <= 1e-9
    return abs(got - expected) <= 1e-6 * abs(expected)


def test_hand_checked_sample_on_snapshot(market, config):
    universe, klines = market
    scan_time = klines["15m"]["close_time"].max()
    closed = {
        timeframe: frame.loc[frame["close_time"] <= scan_time].copy() for timeframe, frame in klines.items()
    }
    chosen = []
    for symbol in universe.sort_values("rank")["symbol"]:
        ok = True
        for timeframe in TIMEFRAMES:
            part = closed[timeframe].loc[closed[timeframe]["symbol"] == symbol]
            if len(part) < config.min_bars:
                ok = False
                break
        if ok:
            chosen.append(symbol)
        if len(chosen) == 5:
            break
    assert len(chosen) == 5

    rows = []
    for symbol in chosen:
        for timeframe in TIMEFRAMES:
            part = (
                closed[timeframe]
                .loc[closed[timeframe]["symbol"] == symbol]
                .sort_values("open_time")
            )
            close = part["close"].to_numpy()
            volume = part["volume"].to_numpy()
            screener_ema50 = ema(close, 50)
            screener_ema200 = ema(close, 200)
            screener_rsi = rsi_wilder(close, 14)
            screener_median = volume_median(volume, 20)
            ref_ema50 = _ref_ema(close, 50)
            ref_ema200 = _ref_ema(close, 200)
            ref_rsi = _ref_rsi(close, 14)
            ref_median = _ref_median(volume, 20, len(volume) - 1)
            last = len(close) - 1
            assert volume_median_last(volume, 20) == screener_median[last]
            pairs = [
                ("ema50", float(screener_ema50[last]), ref_ema50[last]),
                ("ema200", float(screener_ema200[last]), ref_ema200[last]),
                ("rsi14", float(screener_rsi[last]), ref_rsi[last]),
                ("volume_median20", float(screener_median[last]), ref_median),
            ]
            for name, got, expected in pairs:
                assert expected is not None and got == got
                assert _close_enough(got, expected), (symbol, timeframe, name, got, expected)
            rows.append(
                {
                    "symbol": symbol,
                    "timeframe": timeframe,
                    "open_time": pd.Timestamp(part["open_time"].iloc[-1]).isoformat(),
                    "close": float(close[last]),
                    "ema50": float(screener_ema50[last]),
                    "ema200": float(screener_ema200[last]),
                    "rsi14": float(screener_rsi[last]),
                    "volume_median20": float(screener_median[last]),
                    "ema50_reference": ref_ema50[last],
                    "ema200_reference": ref_ema200[last],
                    "rsi14_reference": ref_rsi[last],
                    "volume_median20_reference": ref_median,
                }
            )

    assert len(rows) == 20
    OUT.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(OUT, index=False)
    assert OUT.is_file()
    saved = pd.read_csv(OUT)
    assert len(saved) == 20
    assert set(saved["symbol"]) == set(chosen)
    assert set(saved["timeframe"]) == set(TIMEFRAMES)
