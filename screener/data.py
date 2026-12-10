"""Load the committed snapshot, check it, and cut bars that are not closed at T."""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pandas as pd

from screener import KLINE_COLUMNS, KLINE_FILES, REPO_ROOT, TIMEFRAMES

logger = logging.getLogger("screener")


class DataError(Exception):
    """The snapshot or a kline frame cannot be used."""


def parse_time(value) -> pd.Timestamp:
    """Parse a scan time. Naive values are UTC. Aware values are converted to UTC."""
    if value is None or (isinstance(value, str) and not value.strip()):
        raise DataError("Scan time T is empty")
    try:
        timestamp = pd.Timestamp(value)
    except (TypeError, ValueError) as exc:
        raise DataError(f"Could not parse scan time {value!r}") from exc
    if timestamp.tzinfo is None:
        timestamp = timestamp.tz_localize("UTC")
    else:
        timestamp = timestamp.tz_convert("UTC")
    return timestamp


def normalize_display(timestamp) -> pd.Timestamp:
    """Snap a Binance close time (…:59.999) up to the candle boundary for display."""
    stamp = pd.Timestamp(timestamp)
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize("UTC")
    else:
        stamp = stamp.tz_convert("UTC")
    if stamp.microsecond >= 998_000:
        stamp = stamp + pd.Timedelta(microseconds=(1_000_000 - stamp.microsecond))
    return stamp


def format_scan_time(timestamp) -> str:
    stamp = normalize_display(timestamp)
    if stamp.second == 0 and stamp.microsecond == 0:
        return stamp.strftime("%Y-%m-%d %H:%M UTC")
    if stamp.microsecond == 0:
        return stamp.strftime("%Y-%m-%d %H:%M:%S UTC")
    text = stamp.strftime("%Y-%m-%d %H:%M:%S.%f")
    return text.rstrip("0").rstrip(".") + " UTC"


def format_clock(timestamp) -> str:
    stamp = normalize_display(timestamp)
    return stamp.strftime("%H:%M UTC")


def isoformat_utc(timestamp) -> str:
    if timestamp is None or pd.isna(timestamp):
        return ""
    stamp = pd.Timestamp(timestamp)
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize("UTC")
    else:
        stamp = stamp.tz_convert("UTC")
    return stamp.isoformat()


def _as_utc(series: pd.Series, name: str) -> pd.Series:
    if len(series) == 0:
        return pd.to_datetime(series, utc=True)
    converted = pd.to_datetime(series, errors="coerce")
    if converted.isna().any():
        raise DataError(f"{name} has values that are not timestamps")
    tz = converted.dt.tz
    if tz is None:
        raise DataError(f"{name} must be timezone-aware UTC, got naive timestamps")
    return converted.dt.tz_convert("UTC")


def prepare_klines(frame: pd.DataFrame, timeframe: str) -> pd.DataFrame:
    """Check columns, UTC, duplicates, and high < low. Sort by symbol and open time.

    Does not drop bars that are still open. The scan cuts those once T is known.
    """
    missing = [column for column in KLINE_COLUMNS if column not in frame.columns]
    if missing:
        raise DataError(f"{timeframe} klines missing columns: {', '.join(missing)}")
    out = frame.loc[:, list(KLINE_COLUMNS)].copy()
    out["open_time"] = _as_utc(out["open_time"], f"{timeframe} open_time")
    out["close_time"] = _as_utc(out["close_time"], f"{timeframe} close_time")
    out["symbol"] = out["symbol"].astype(str)
    for column in ("open", "high", "low", "close", "volume", "quote_volume"):
        out[column] = pd.to_numeric(out[column], errors="coerce")
        if not np.isfinite(out[column].to_numpy(dtype=float)).all():
            raise DataError(f"{timeframe} klines have a non-finite {column}")
    before = len(out)
    out = out.drop_duplicates(subset=["symbol", "open_time"], keep="first")
    dropped = before - len(out)
    if dropped:
        logger.info("Dropped %s duplicate (symbol, open_time) rows on %s", dropped, timeframe)
        print(f"Dropped {dropped} duplicate (symbol, open_time) rows on {timeframe}")
    bad = out["high"] < out["low"]
    if bool(bad.any()):
        sample = out.loc[bad].iloc[0]
        raise DataError(
            f"{timeframe} klines reject high < low for {sample['symbol']} at {sample['open_time']}"
        )
    out = out.sort_values(["symbol", "open_time"], kind="mergesort").reset_index(drop=True)
    return out


def closed_bars(frame: pd.DataFrame, scan_time: pd.Timestamp) -> pd.DataFrame:
    """Keep bars whose close time is earlier than or equal to T. The forming bar is dropped."""
    scan_time = parse_time(scan_time) if not isinstance(scan_time, pd.Timestamp) else scan_time
    if scan_time.tzinfo is None:
        scan_time = scan_time.tz_localize("UTC")
    else:
        scan_time = scan_time.tz_convert("UTC")
    kept = frame.loc[frame["close_time"] <= scan_time].reset_index(drop=True)
    return kept


def _snapshot_path(snapshot_dir: str | None) -> Path:
    if snapshot_dir is None:
        return REPO_ROOT / "data" / "snapshot"
    path = Path(snapshot_dir)
    if not path.is_absolute():
        path = REPO_ROOT / path
    return path


def load_snapshot(snapshot_dir: str | None = None) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    root = _snapshot_path(snapshot_dir)
    if not root.is_dir() or not (root / "universe.csv").is_file() or not (root / "SOURCE.md").is_file():
        raise DataError(f"Snapshot not found at {root}. Run: python -m screener snapshot")
    missing = [name for name in KLINE_FILES.values() if not (root / name).is_file()]
    if missing:
        raise DataError(
            f"Snapshot at {root} is missing {', '.join(missing)}. Run: python -m screener snapshot"
        )
    universe = pd.read_csv(root / "universe.csv")
    expected = ["symbol", "base_asset", "quote_volume_24h", "rank"]
    if list(universe.columns) != expected:
        raise DataError(f"universe.csv columns must be {', '.join(expected)}")
    klines: dict[str, pd.DataFrame] = {}
    for timeframe, filename in KLINE_FILES.items():
        frame = pd.read_parquet(root / filename)
        klines[timeframe] = prepare_klines(frame, timeframe)
    return universe, klines


def default_scan_time(klines_15m: pd.DataFrame, source: str, now: pd.Timestamp | None = None) -> pd.Timestamp:
    if source == "live":
        return now if now is not None else pd.Timestamp.now(tz="UTC")
    if klines_15m.empty:
        raise DataError("Snapshot has no 15m bars, so there is no scan time T")
    return pd.Timestamp(klines_15m["close_time"].max())


def assert_timeframes(frames: dict) -> None:
    missing = [timeframe for timeframe in TIMEFRAMES if timeframe not in frames]
    if missing:
        raise DataError(f"Klines missing timeframes: {', '.join(missing)}")
