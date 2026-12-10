"""Python multi-timeframe crypto screener. Alert-only: no orders."""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

DISCLAIMER = (
    "This is a coding showcase of a Python multi-timeframe crypto screener "
    "with a Streamlit dashboard. It is alert-only: it places no orders and "
    "connects to no exchange account. It does not guarantee profit, win rate, "
    "or success in any funded-account evaluation, and it is not trading advice."
)

ASSUMPTIONS = (
    "The screener uses public Binance spot candles and closed bars only. "
    "The committed snapshot is a fixed point in time; live scans depend on "
    "Binance availability. Scores rank how many written conditions are met; "
    "they are not a forecast."
)

TIMEFRAMES = ("15m", "1h", "4h", "1D")

BINANCE_INTERVAL = {
    "15m": "15m",
    "1h": "1h",
    "4h": "4h",
    "1D": "1d",
}

KLINE_FILES = {
    "15m": "klines_15m.parquet",
    "1h": "klines_1h.parquet",
    "4h": "klines_4h.parquet",
    "1D": "klines_1d.parquet",
}

KLINE_COLUMNS = (
    "symbol",
    "open_time",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "close_time",
    "quote_volume",
)

WEIGHT_KEYS = (
    "htf_1d",
    "htf_4h",
    "pullback_1h",
    "pullback_15m",
    "rsi_1h",
    "rsi_15m",
    "volume_1h",
    "volume_15m",
)

DISPLAY_COLUMNS = (
    "rank",
    "symbol",
    "side",
    "grade",
    "score",
    "long_score",
    "short_score",
    "1D trend",
    "4h trend",
    "1h pullback",
    "15m pullback",
    "1h RSI14",
    "15m RSI14",
    "1h vol x median",
    "15m vol x median",
    "quote_volume_24h",
    "status",
)

RESULT_COLUMNS = DISPLAY_COLUMNS + (
    "scan_time",
    "bar_open_time_15m",
    "bar_open_time_1h",
    "bar_open_time_4h",
    "bar_open_time_1d",
)
