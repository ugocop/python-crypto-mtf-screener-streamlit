"""Download public Binance candles and write data/snapshot."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import requests

from screener import BINANCE_INTERVAL, KLINE_COLUMNS, KLINE_FILES, TIMEFRAMES
from screener.binance import BinanceClient, BinanceError, retry_after_seconds
from screener.config import Config
from screener.data import format_scan_time
from screener.universe import select_universe


def _klines_frame(symbol: str, payload) -> pd.DataFrame:
    if not isinstance(payload, list):
        raise BinanceError(f"Unexpected klines payload for {symbol}: {str(payload)[:200]}")
    if not payload:
        return pd.DataFrame(columns=list(KLINE_COLUMNS))
    open_ms = []
    close_ms = []
    open_px = []
    high_px = []
    low_px = []
    close_px = []
    volume = []
    quote = []
    for candle in payload:
        if not isinstance(candle, (list, tuple)) or len(candle) < 8:
            raise BinanceError(f"Malformed kline for {symbol}")
        open_ms.append(int(candle[0]))
        open_px.append(float(candle[1]))
        high_px.append(float(candle[2]))
        low_px.append(float(candle[3]))
        close_px.append(float(candle[4]))
        volume.append(float(candle[5]))
        close_ms.append(int(candle[6]))
        quote.append(float(candle[7]))
    return pd.DataFrame(
        {
            "symbol": symbol,
            "open_time": pd.to_datetime(open_ms, unit="ms", utc=True),
            "open": np.asarray(open_px, dtype=np.float64),
            "high": np.asarray(high_px, dtype=np.float64),
            "low": np.asarray(low_px, dtype=np.float64),
            "close": np.asarray(close_px, dtype=np.float64),
            "volume": np.asarray(volume, dtype=np.float64),
            "close_time": pd.to_datetime(close_ms, unit="ms", utc=True),
            "quote_volume": np.asarray(quote, dtype=np.float64),
        }
    )


def _get_on_host(host: str, path: str, params: dict, timeout: float = 10.0):
    """One host, with a single HTTP 429 retry. Connection errors propagate to the caller."""
    session = requests.Session()
    session.headers["User-Agent"] = "python-crypto-mtf-screener"
    url = host.rstrip("/") + path
    for attempt in (1, 2):
        try:
            response = session.get(url, params=params, timeout=timeout)
        except (requests.ConnectionError, requests.Timeout) as exc:
            raise BinanceError(f"connection error on {host}{path}: {exc}") from exc
        if response.status_code == 429:
            if attempt == 2:
                raise BinanceError(f"Binance rate limit (HTTP 429) on {host}{path} after one retry. Stop.")
            wait = retry_after_seconds(response.headers)
            import time

            time.sleep(wait)
            continue
        if response.status_code in (403, 451):
            raise BinanceError(f"HTTP {response.status_code} from {host}{path}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise BinanceError(f"Non-JSON from {host}{path} (HTTP {response.status_code})") from exc
        if response.status_code >= 400:
            raise BinanceError(f"Binance HTTP {response.status_code} on {host}{path}: {str(payload)[:300]}")
        if isinstance(payload, dict) and isinstance(payload.get("code"), int) and payload["code"] < 0:
            raise BinanceError(f"Binance error on {host}{path}: {payload.get('code')}: {payload.get('msg')}")
        return payload
    raise BinanceError(f"Binance request failed on {host}{path}")


def _download_symbol_klines(host: str, fallback: str | None, symbol: str, timeframe: str, limit: int) -> pd.DataFrame:
    params = {"symbol": symbol, "interval": BINANCE_INTERVAL[timeframe], "limit": limit}
    try:
        payload = _get_on_host(host, "/api/v3/klines", params)
    except BinanceError:
        if not fallback or fallback == host:
            raise
        payload = _get_on_host(fallback, "/api/v3/klines", params)
    return _klines_frame(symbol, payload)


def fetch_market(config: Config, client: BinanceClient | None = None, workers: int = 6):
    """Download the top-N universe and closed klines. Forming bars are dropped."""
    client = client or BinanceClient()
    exchange_info = client.get_json("/api/v3/exchangeInfo")
    tickers = client.get_json("/api/v3/ticker/24hr")
    universe = select_universe(exchange_info, tickers, config)
    if universe.empty:
        raise BinanceError("Universe is empty after USDT, stablecoin, and leveraged filters.")

    host = client.host_used or client.hosts[0]
    fallback = next((item for item in client.hosts if item != host), None)
    jobs = []
    for symbol in universe["symbol"].tolist():
        for timeframe in TIMEFRAMES:
            jobs.append((symbol, timeframe, config.bars[timeframe]))

    frames: dict[str, list[pd.DataFrame]] = {timeframe: [] for timeframe in TIMEFRAMES}
    done = 0
    total = len(jobs)
    print(f"Downloading {len(universe)} symbols x {len(TIMEFRAMES)} timeframes from {host}", flush=True)

    def run(job):
        symbol, timeframe, limit = job
        return symbol, timeframe, _download_symbol_klines(host, fallback, symbol, timeframe, limit)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(run, job) for job in jobs]
        for future in as_completed(futures):
            symbol, timeframe, frame = future.result()
            frames[timeframe].append(frame)
            done += 1
            if done % 40 == 0 or done == total:
                print(f"klines {done}/{total} ({symbol} {timeframe})", flush=True)

    local_now = pd.Timestamp(datetime.now(timezone.utc))
    try:
        server = client.get_json("/api/v3/time")
        server_time = pd.to_datetime(int(server["serverTime"]), unit="ms", utc=True)
    except (BinanceError, KeyError, TypeError, ValueError):
        server_time = local_now
    cutoff = min(pd.Timestamp(server_time), pd.Timestamp(local_now))

    klines: dict[str, pd.DataFrame] = {}
    for timeframe, parts in frames.items():
        if not parts:
            klines[timeframe] = pd.DataFrame(columns=list(KLINE_COLUMNS))
            continue
        combined = pd.concat(parts, ignore_index=True)
        combined = combined.loc[combined["close_time"] <= cutoff].reset_index(drop=True)
        combined = combined.sort_values(["symbol", "open_time"], kind="mergesort").reset_index(drop=True)
        klines[timeframe] = combined

    meta = {
        "download_time": cutoff,
        "local_time": local_now,
        "server_time": pd.Timestamp(server_time),
        "hosts_used": list(client.hosts_used),
        "fallback_notes": list(client.fallback_notes),
        "symbol_count": int(len(universe)),
    }
    return universe, klines, meta


def _fmt(timestamp) -> str:
    if timestamp is None or pd.isna(timestamp):
        return "n/a"
    return pd.Timestamp(timestamp).isoformat()


def write_snapshot(universe: pd.DataFrame, klines: dict[str, pd.DataFrame], meta: dict, snapshot_dir: str, config: Config) -> None:
    from pathlib import Path

    root = Path(snapshot_dir)
    root.mkdir(parents=True, exist_ok=True)
    universe.to_csv(root / "universe.csv", index=False)
    lines = [
        "# Snapshot source",
        "",
        f"- Download time (UTC): {_fmt(meta['download_time'])}",
        f"- Binance server time (UTC): {_fmt(meta['server_time'])}",
        f"- Hosts used: {', '.join(meta['hosts_used']) if meta['hosts_used'] else 'n/a'}",
        f"- Symbol count: {meta['symbol_count']}",
        f"- Universe: top {config.universe_size} USDT spot pairs by 24h quote volume "
        f"({meta['symbol_count']} kept)",
        "",
        "## Bar counts",
        "",
        "| Timeframe | Rows | Symbols | First open (UTC) | Last close (UTC) |",
        "| --- | ---: | ---: | --- | --- |",
    ]
    for timeframe in TIMEFRAMES:
        frame = klines[timeframe]
        filename = KLINE_FILES[timeframe]
        frame.to_parquet(root / filename, index=False)
        symbols = int(frame["symbol"].nunique()) if not frame.empty else 0
        first = _fmt(frame["open_time"].min()) if not frame.empty else "n/a"
        last = _fmt(frame["close_time"].max()) if not frame.empty else "n/a"
        lines.append(f"| {timeframe} | {len(frame)} | {symbols} | {first} | {last} |")
    lines.extend(
        [
            "",
            "## Exclusions",
            "",
            "- Stablecoin bases: " + ", ".join(config.stablecoin_bases),
            "- Leveraged suffixes: "
            + ", ".join(config.leveraged_suffixes)
            + ". A base is excluded only when it ends with one of these and the remaining prefix "
            + "is itself a base asset with a USDT spot pair (BTCUP is excluded, JUP and SYRUP are kept).",
            "- Non-TRADING symbols, non-USDT quotes, and symbols that are not spot-enabled are excluded.",
            "- Tokenized equities: symbols whose exchangeInfo permissionSets include "
            + (", ".join(config.tokenized_equity_permissions) or "(none)")
            + ". This is Binance's marker for stock and ETF tokens such as NVDAB and TSLAB. "
            + "A base is not removed only because its ticker ends in B, so BNB, ARB, and SHIB stay.",
            "",
            "## Endpoints",
            "",
            "- GET /api/v3/exchangeInfo",
            "- GET /api/v3/ticker/24hr",
            "- GET /api/v3/klines (one request per symbol and timeframe, limit at most 1000)",
            "- GET /api/v3/time (clock used to drop the still-forming bar)",
            "",
            "No API key. Bars whose close time is after the download time were not stored.",
            "",
        ]
    )
    if meta["fallback_notes"]:
        lines.extend(["## Host fallback", "", *[f"- {note}" for note in meta["fallback_notes"]], ""])
    lines.append(f"Display download time: {format_scan_time(meta['download_time'])}")
    lines.append("")
    (root / "SOURCE.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote snapshot to {root} ({meta['symbol_count']} symbols)", flush=True)
