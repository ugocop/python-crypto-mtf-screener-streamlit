"""USDT spot universe: drop stablecoins and leveraged tokens, keep the top N by 24h quote volume."""

from __future__ import annotations

import pandas as pd

from screener.config import Config


def spot_allowed(symbol: dict) -> bool:
    """True when the symbol is allowed to trade on Binance spot."""
    if "isSpotTradingAllowed" in symbol:
        return bool(symbol["isSpotTradingAllowed"])
    permissions = symbol.get("permissions") or []
    if isinstance(permissions, list) and any(item == "SPOT" for item in permissions):
        return True
    for group in symbol.get("permissionSets") or []:
        if isinstance(group, (list, tuple)) and "SPOT" in group:
            return True
    return False


def permission_groups(symbol: dict) -> set[str]:
    groups: set[str] = set()
    for group in symbol.get("permissionSets") or []:
        if isinstance(group, (list, tuple)):
            groups.update(str(item) for item in group)
    permissions = symbol.get("permissions") or []
    if isinstance(permissions, list):
        groups.update(item for item in permissions if isinstance(item, str))
    return groups


def is_tokenized_equity(symbol: dict, markers: list[str]) -> bool:
    """True when exchangeInfo marks the symbol as a tokenized equity.

    Binance puts TRD_GRP_261 on the stock and ETF tokens (NVDAB, TSLAB, ...).
    A ticker that only ends in B is not enough: BNB, ARB, and SHIB do not
    carry that permission and stay in the universe.
    """
    if not markers:
        return False
    groups = permission_groups(symbol)
    return any(marker in groups for marker in markers)


def is_leveraged_token(base: str, suffixes: list[str], usdt_bases: set[str]) -> bool:
    """Exclude BASE+UP/DOWN/BULL/BEAR only when the prefix itself has a USDT spot pair.

    JUP and SYRUP stay in: the leftover prefix is not a USDT spot base.
    BTCUP is excluded because BTC has a USDT spot pair.
    """
    for suffix in sorted(suffixes, key=len, reverse=True):
        if not suffix or not base.endswith(suffix) or len(base) <= len(suffix):
            continue
        prefix = base[: -len(suffix)]
        if prefix in usdt_bases:
            return True
    return False


def _quote_volumes(tickers) -> dict[str, float]:
    if isinstance(tickers, dict):
        if "symbol" in tickers:
            tickers = [tickers]
        else:
            raise ValueError("ticker/24hr response is not a list of symbols")
    volumes: dict[str, float] = {}
    for row in tickers:
        symbol = row.get("symbol")
        if not symbol:
            continue
        try:
            volumes[symbol] = float(row.get("quoteVolume") or 0.0)
        except (TypeError, ValueError):
            volumes[symbol] = 0.0
    return volumes


def select_universe(exchange_info: dict, tickers, config: Config) -> pd.DataFrame:
    symbols = exchange_info.get("symbols") if isinstance(exchange_info, dict) else None
    if not isinstance(symbols, list):
        raise ValueError("exchangeInfo response has no symbols list")
    volumes = _quote_volumes(tickers)
    stable = set(config.stablecoin_bases)
    usdt_bases: set[str] = set()
    for info in symbols:
        if info.get("quoteAsset") == "USDT" and spot_allowed(info) and info.get("baseAsset"):
            usdt_bases.add(info["baseAsset"])

    rows: list[dict] = []
    for info in symbols:
        if info.get("quoteAsset") != "USDT":
            continue
        if info.get("status") != "TRADING":
            continue
        if not spot_allowed(info):
            continue
        base = info.get("baseAsset") or ""
        symbol = info.get("symbol") or ""
        if not base or not symbol:
            continue
        if base in stable:
            continue
        if is_leveraged_token(base, config.leveraged_suffixes, usdt_bases):
            continue
        if is_tokenized_equity(info, config.tokenized_equity_permissions):
            continue
        rows.append(
            {
                "symbol": symbol,
                "base_asset": base,
                "quote_volume_24h": volumes.get(symbol, 0.0),
            }
        )

    rows.sort(key=lambda row: (-row["quote_volume_24h"], row["symbol"]))
    kept = rows[: config.universe_size]
    for rank, row in enumerate(kept, start=1):
        row["rank"] = rank
    frame = pd.DataFrame(kept, columns=["symbol", "base_asset", "quote_volume_24h", "rank"])
    return frame
