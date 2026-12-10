"""Closed bars, alignment, no lookahead, and deterministic ranking on the snapshot."""

from pathlib import Path

import pandas as pd

from screener.data import closed_bars
from screener.scan import run_scan

DURATIONS_MS = {
    "15m": 15 * 60 * 1000,
    "1h": 60 * 60 * 1000,
    "4h": 4 * 60 * 60 * 1000,
    "1D": 24 * 60 * 60 * 1000,
}


def _expected_open(scan_time, timeframe: str) -> pd.Timestamp:
    """Latest open whose Binance close (open + duration - 1 ms) is <= T."""
    stamp = pd.Timestamp(scan_time)
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize("UTC")
    else:
        stamp = stamp.tz_convert("UTC")
    # Nanoseconds as an int, so the millisecond grid does not depend on float rounding.
    t_ms = int(stamp.value // 1_000_000)
    duration = DURATIONS_MS[timeframe]
    open_ms = ((t_ms + 1 - duration) // duration) * duration
    return pd.to_datetime(int(open_ms), unit="ms", utc=True)


def _symbol_frame(klines, timeframe, symbol):
    frame = klines[timeframe]
    return frame.loc[frame["symbol"] == symbol].sort_values("open_time")


def test_forming_bar_is_dropped_on_each_timeframe(market):
    _universe, klines = market
    symbol = "BTCUSDT"
    if symbol not in set(klines["15m"]["symbol"]):
        symbol = klines["15m"]["symbol"].iloc[0]
    for timeframe in ("15m", "1h", "4h", "1D"):
        bars = _symbol_frame(klines, timeframe, symbol)
        assert len(bars) > 10
        forming = bars.iloc[len(bars) // 2]
        scan_time = forming["open_time"] + (forming["close_time"] - forming["open_time"]) / 2
        assert forming["close_time"] > scan_time
        kept = closed_bars(bars, scan_time)
        assert forming["open_time"] not in set(kept["open_time"])
        assert kept["close_time"].max() <= scan_time
        previous = bars.loc[bars["close_time"] <= scan_time].iloc[-1]
        assert previous["close_time"] <= scan_time
        assert previous["open_time"] == kept.iloc[-1]["open_time"]


def test_htf_ltf_alignment_at_15m_boundary(market, config, tmp_path):
    universe, klines = market
    opens = pd.to_datetime(klines["15m"]["open_time"].drop_duplicates()).sort_values()
    candidates = [stamp for stamp in opens if pd.Timestamp(stamp).minute in (15, 30, 45)]
    assert candidates, "snapshot has no 15m open at :15, :30, or :45"
    scan_time = pd.Timestamp(candidates[-1])
    assert scan_time.minute != 0
    result = run_scan(
        config,
        source="snapshot",
        as_of=scan_time,
        universe=universe,
        klines=klines,
        output_dir=tmp_path,
        reset_alerts=True,
    )
    symbol = universe.sort_values("rank").iloc[0]["symbol"]
    row = result.results.loc[result.results["symbol"] == symbol].iloc[0]
    assert row["status"] == "ok"
    expected = {
        "bar_open_time_15m": _expected_open(scan_time, "15m"),
        "bar_open_time_1h": _expected_open(scan_time, "1h"),
        "bar_open_time_4h": _expected_open(scan_time, "4h"),
        "bar_open_time_1d": _expected_open(scan_time, "1D"),
    }
    for column, stamp in expected.items():
        assert pd.Timestamp(row[column]) == stamp, (column, row[column], stamp)
    assert pd.Timestamp(row["bar_open_time_15m"]) == scan_time - pd.Timedelta(minutes=15)
    assert pd.Timestamp(row["bar_open_time_1h"]) < scan_time.floor("h")
    assert pd.Timestamp(row["bar_open_time_4h"]) < scan_time.floor("4h")
    assert pd.Timestamp(row["bar_open_time_1d"]) < scan_time.floor("D")


def test_no_lookahead_when_later_bars_are_removed(market, config, tmp_path):
    universe, klines = market
    times = pd.to_datetime(klines["15m"]["close_time"]).sort_values().unique()
    scan_time = pd.Timestamp(times[-30])
    full = run_scan(
        config,
        source="snapshot",
        as_of=scan_time,
        universe=universe,
        klines=klines,
        output_dir=tmp_path / "full",
        reset_alerts=True,
    )
    trimmed = {timeframe: frame.loc[frame["close_time"] <= scan_time].copy() for timeframe, frame in klines.items()}
    assert any(len(trimmed[tf]) < len(klines[tf]) for tf in klines)
    cut = run_scan(
        config,
        source="snapshot",
        as_of=scan_time,
        universe=universe,
        klines=trimmed,
        output_dir=tmp_path / "cut",
        reset_alerts=True,
    )
    pd.testing.assert_frame_equal(full.results.reset_index(drop=True), cut.results.reset_index(drop=True))


def test_write_outputs_false_leaves_alert_files_unchanged(market, config, tmp_path):
    universe, klines = market
    log_path = tmp_path / "alerts.log"
    state_path = tmp_path / "alert_state.json"
    log_path.write_text("sentinel-log\n", encoding="utf-8")
    state_path.write_text('{"keys": ["sentinel"]}\n', encoding="utf-8")
    before_log = log_path.read_bytes()
    before_state = state_path.read_bytes()
    run_scan(
        config,
        source="snapshot",
        universe=universe,
        klines=klines,
        output_dir=tmp_path,
        write_outputs=False,
    )
    assert log_path.read_bytes() == before_log
    assert state_path.read_bytes() == before_state
    assert not (tmp_path / "scan_results.csv").exists()
    assert not (tmp_path / "alerts.jsonl").exists()


def test_snapshot_scans_are_deterministic_and_order_independent(market, config, tmp_path):
    universe, klines = market
    first = tmp_path / "first"
    second = tmp_path / "second"
    run_scan(config, source="snapshot", universe=universe, klines=klines, output_dir=first, reset_alerts=True)
    run_scan(config, source="snapshot", universe=universe, klines=klines, output_dir=second, reset_alerts=True)
    assert (first / "scan_results.csv").read_bytes() == (second / "scan_results.csv").read_bytes()

    shuffled_universe = universe.sample(frac=1.0, random_state=7).reset_index(drop=True)
    shuffled_klines = {
        timeframe: frame.sample(frac=1.0, random_state=11).reset_index(drop=True) for timeframe, frame in klines.items()
    }
    third = tmp_path / "shuffled"
    run_scan(
        config,
        source="snapshot",
        universe=shuffled_universe,
        klines=shuffled_klines,
        output_dir=third,
        reset_alerts=True,
    )
    assert (third / "scan_results.csv").read_bytes() == (first / "scan_results.csv").read_bytes()
    ranked = pd.read_csv(first / "scan_results.csv")
    assert ranked["rank"].tolist() == list(range(1, len(ranked) + 1))
    assert len(ranked) == len(universe)
