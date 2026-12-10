"""One scan: universe, closed bars, conditions, scores, alerts, outputs."""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from screener import DISPLAY_COLUMNS, RESULT_COLUMNS, TIMEFRAMES
from screener.alerts import peek_alert_counts, process_alerts
from screener.binance import BinanceClient
from screener.conditions import evaluate_symbol
from screener.config import Config
from screener.data import (
    assert_timeframes,
    closed_bars,
    default_scan_time,
    format_scan_time,
    isoformat_utc,
    load_snapshot,
    parse_time,
    prepare_klines,
)
from screener.scoring import qualifies_for_alert, rank_results, score_symbol
from screener.snapshot import fetch_market


@dataclass
class ScanResult:
    results: pd.DataFrame
    summary: dict
    klines: dict[str, pd.DataFrame]
    has_bars_after_t: dict[str, bool]
    scan_time: pd.Timestamp
    source: str
    config: Config
    alert_messages: list[str]


def _blank_number(value):
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _grade_counts(long_grades: list[str], short_grades: list[str], counted: list[bool]) -> dict:
    def tally(grades: list[str]) -> dict:
        counts = {"A": 0, "B": 0, "C": 0, "none": 0}
        for grade, keep in zip(grades, counted):
            if not keep:
                continue
            if grade in ("A", "B", "C"):
                counts[grade] += 1
            else:
                counts["none"] += 1
        return counts

    return {"long": tally(long_grades), "short": tally(short_grades)}


def _symbol_frames(closed: dict[str, pd.DataFrame]) -> dict[str, dict[str, pd.DataFrame]]:
    grouped: dict[str, dict[str, pd.DataFrame]] = {}
    for timeframe, frame in closed.items():
        if frame.empty:
            continue
        for symbol, group in frame.groupby("symbol", sort=False):
            grouped.setdefault(str(symbol), {})[timeframe] = group
    return grouped


def run_scan(
    config: Config,
    *,
    source: str | None = None,
    as_of=None,
    send: bool = False,
    reset_alerts: bool = False,
    sender=None,
    token: str | None = None,
    chat_id: str | None = None,
    universe: pd.DataFrame | None = None,
    klines: dict[str, pd.DataFrame] | None = None,
    output_dir: str | None = None,
    write_outputs: bool = True,
    client: BinanceClient | None = None,
) -> ScanResult:
    source = source or config.source
    if source not in ("snapshot", "live"):
        raise ValueError(f"source must be snapshot or live, got {source!r}")

    if universe is None or klines is None:
        if source == "snapshot":
            universe, klines = load_snapshot(config.snapshot_dir)
        else:
            universe, klines, _meta = fetch_market(config, client or BinanceClient())
    else:
        universe = universe.copy()
        klines = {timeframe: frame.copy() for timeframe, frame in klines.items()}

    assert_timeframes(klines)
    prepared = {timeframe: prepare_klines(frame, timeframe) for timeframe, frame in klines.items()}
    scan_time = parse_time(as_of) if as_of is not None else default_scan_time(prepared["15m"], source)

    has_bars_after_t = {}
    closed = {}
    for timeframe, frame in prepared.items():
        has_bars_after_t[timeframe] = bool((frame["close_time"] > scan_time).any())
        closed[timeframe] = closed_bars(frame, scan_time)

    by_symbol = _symbol_frames(closed)
    rows = []
    long_grades: list[str] = []
    short_grades: list[str] = []
    counted: list[bool] = []
    details: dict[str, dict] = {}

    for record in universe.itertuples(index=False):
        symbol = str(record.symbol)
        quote_volume = float(record.quote_volume_24h)
        groups = by_symbol.get(symbol, {})
        enough = all(timeframe in groups and len(groups[timeframe]) >= config.min_bars for timeframe in TIMEFRAMES)
        base = {
            "symbol": symbol,
            "quote_volume_24h": quote_volume,
            "scan_time": isoformat_utc(scan_time),
        }
        if not enough:
            rows.append(
                {
                    **base,
                    "side": "",
                    "grade": "",
                    "score": None,
                    "long_score": None,
                    "short_score": None,
                    "1D trend": "",
                    "4h trend": "",
                    "1h pullback": "",
                    "15m pullback": "",
                    "1h RSI14": None,
                    "15m RSI14": None,
                    "1h vol x median": None,
                    "15m vol x median": None,
                    "status": "insufficient_history",
                    "bar_open_time_15m": isoformat_utc(groups["15m"]["open_time"].iloc[-1]) if "15m" in groups and len(groups["15m"]) else "",
                    "bar_open_time_1h": isoformat_utc(groups["1h"]["open_time"].iloc[-1]) if "1h" in groups and len(groups["1h"]) else "",
                    "bar_open_time_4h": isoformat_utc(groups["4h"]["open_time"].iloc[-1]) if "4h" in groups and len(groups["4h"]) else "",
                    "bar_open_time_1d": isoformat_utc(groups["1D"]["open_time"].iloc[-1]) if "1D" in groups and len(groups["1D"]) else "",
                }
            )
            long_grades.append("")
            short_grades.append("")
            counted.append(False)
            continue

        flags = evaluate_symbol({timeframe: groups[timeframe] for timeframe in TIMEFRAMES}, config)
        scored = score_symbol(flags, config)
        details[symbol] = {"flags": flags, "scored": scored}
        rows.append(
            {
                **base,
                "side": scored["side"],
                "grade": scored["grade"],
                "score": scored["score"],
                "long_score": scored["long_score"],
                "short_score": scored["short_score"],
                "1D trend": flags["trend_1d"],
                "4h trend": flags["trend_4h"],
                "1h pullback": scored["pullback_1h"],
                "15m pullback": scored["pullback_15m"],
                "1h RSI14": _blank_number(flags["rsi_1h"]),
                "15m RSI14": _blank_number(flags["rsi_15m"]),
                "1h vol x median": _blank_number(flags["volume_ratio_1h"]),
                "15m vol x median": _blank_number(flags["volume_ratio_15m"]),
                "status": "ok",
                "bar_open_time_15m": isoformat_utc(flags["bar_open_time_15m"]),
                "bar_open_time_1h": isoformat_utc(flags["bar_open_time_1h"]),
                "bar_open_time_4h": isoformat_utc(flags["bar_open_time_4h"]),
                "bar_open_time_1d": isoformat_utc(flags["bar_open_time_1d"]),
            }
        )
        long_grades.append(scored["long_grade"])
        short_grades.append(scored["short_grade"])
        counted.append(True)

    results = rank_results(pd.DataFrame(rows))
    for column in RESULT_COLUMNS:
        if column not in results.columns:
            results[column] = None
    results = results.loc[:, list(RESULT_COLUMNS)]

    candidates = []
    for row in results.itertuples(index=False):
        if row.status != "ok" or row.symbol not in details:
            continue
        info = details[row.symbol]
        if not qualifies_for_alert(info["scored"], config):
            continue
        flags = info["flags"]
        scored = info["scored"]
        candidates.append(
            {
                "scan_time": scan_time,
                "symbol": row.symbol,
                "side": row.side,
                "grade": row.grade,
                "score": row.score,
                "bar_open_time_15m": flags["bar_open_time_15m"],
                "trend_1d": flags["trend_1d"],
                "trend_4h": flags["trend_4h"],
                "pullback_1h": scored["pullback_1h"],
                "pullback_15m": scored["pullback_15m"],
                "rsi_1h": flags["rsi_1h"],
                "rsi_15m": flags["rsi_15m"],
                "rsi_band_1h": flags["rsi_band_1h"],
                "rsi_band_15m": flags["rsi_band_15m"],
                "volume_ratio_1h": flags["volume_ratio_1h"],
                "volume_ratio_15m": flags["volume_ratio_15m"],
                "conditions": {
                    "trend_1d": flags["trend_1d"],
                    "trend_4h": flags["trend_4h"],
                    "pullback_long_1h": flags["pullback_long_1h"],
                    "pullback_short_1h": flags["pullback_short_1h"],
                    "pullback_long_15m": flags["pullback_long_15m"],
                    "pullback_short_15m": flags["pullback_short_15m"],
                    "rsi_1h": flags["rsi_1h"],
                    "rsi_15m": flags["rsi_15m"],
                    "rsi_band_1h": flags["rsi_band_1h"],
                    "rsi_band_15m": flags["rsi_band_15m"],
                    "volume_ratio_1h": flags["volume_ratio_1h"],
                    "volume_ratio_15m": flags["volume_ratio_15m"],
                    "volume_spike_1h": flags["volume_spike_1h"],
                    "volume_spike_15m": flags["volume_spike_15m"],
                    "points_long": scored["points_long"],
                    "points_short": scored["points_short"],
                    "long_score": scored["long_score"],
                    "short_score": scored["short_score"],
                },
            }
        )

    out_dir = Path(output_dir or config.output_dir)
    if send:
        token = os.environ.get("TELEGRAM_BOT_TOKEN") if token is None else token
        chat_id = os.environ.get("TELEGRAM_CHAT_ID") if chat_id is None else chat_id
    else:
        token = None
        chat_id = None

    if write_outputs:
        alert_stats = process_alerts(
            candidates,
            out_dir,
            send=send,
            token=token,
            chat_id=chat_id,
            sender=sender,
            reset=reset_alerts,
        )
    else:
        alert_stats = peek_alert_counts(candidates, out_dir)

    insufficient = int((results["status"] == "insufficient_history").sum())
    summary = {
        "scan_time": isoformat_utc(scan_time),
        "source": source,
        "symbols_total": int(len(results)),
        "symbols_scanned": int((results["status"] == "ok").sum()),
        "insufficient_history": insufficient,
        "grade_counts": _grade_counts(long_grades, short_grades, counted),
        "alerts_new": alert_stats["alerts_new"],
        "alerts_duplicate": alert_stats["alerts_duplicate"],
        "alerts_sent": alert_stats["alerts_sent"],
    }

    if write_outputs:
        out_dir.mkdir(parents=True, exist_ok=True)
        results.to_csv(out_dir / "scan_results.csv", index=False, na_rep="")
        (out_dir / "scan_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        print(
            f"Scan {format_scan_time(scan_time)} source={source} "
            f"symbols={summary['symbols_total']} scanned={summary['symbols_scanned']} "
            f"insufficient={summary['insufficient_history']}"
        )
        print(
            "Grades long "
            f"A={summary['grade_counts']['long']['A']} "
            f"B={summary['grade_counts']['long']['B']} "
            f"C={summary['grade_counts']['long']['C']} "
            f"none={summary['grade_counts']['long']['none']} | short "
            f"A={summary['grade_counts']['short']['A']} "
            f"B={summary['grade_counts']['short']['B']} "
            f"C={summary['grade_counts']['short']['C']} "
            f"none={summary['grade_counts']['short']['none']}"
        )
        print(
            f"Alerts new={summary['alerts_new']} duplicate={summary['alerts_duplicate']} "
            f"sent={summary['alerts_sent']}"
        )
        print(f"Wrote {out_dir / 'scan_results.csv'}")

    return ScanResult(
        results=results,
        summary=summary,
        klines=closed,
        has_bars_after_t=has_bars_after_t,
        scan_time=scan_time,
        source=source,
        config=config,
        alert_messages=list(alert_stats["messages"]),
    )


def filter_view(results: pd.DataFrame, *, side: str = "all", minimum_grade: str = "all", search: str = "") -> pd.DataFrame:
    """View filters. They do not recompute scores."""
    view = results
    if side and side != "all":
        view = view.loc[view["side"] == side]
    if minimum_grade == "A":
        view = view.loc[view["grade"] == "A"]
    elif minimum_grade == "B":
        view = view.loc[view["grade"].isin(["A", "B"])]
    elif minimum_grade == "C":
        view = view.loc[view["grade"].isin(["A", "B", "C"])]
    text = (search or "").strip()
    if text:
        view = view.loc[view["symbol"].str.contains(text, case=False, na=False)]
    return view.loc[:, list(DISPLAY_COLUMNS)]
