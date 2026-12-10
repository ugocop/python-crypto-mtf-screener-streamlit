"""USDT spot filter: stablecoins, leveraged tokens, non-trading, top N."""

from dataclasses import replace

from screener.config import load_config
from screener.universe import select_universe


def _symbol(symbol, base, quote="USDT", status="TRADING", spot=True):
    return {
        "symbol": symbol,
        "status": status,
        "baseAsset": base,
        "quoteAsset": quote,
        "isSpotTradingAllowed": spot,
    }


def test_universe_keeps_valid_usdt_pairs_sorted_by_quote_volume():
    config = replace(load_config(), universe_size=2)
    exchange = {
        "symbols": [
            _symbol("BTCUSDT", "BTC"),
            _symbol("ETHUSDT", "ETH"),
            _symbol("JUPUSDT", "JUP"),
            _symbol("SOLUSDT", "SOL"),
            _symbol("USDCUSDT", "USDC"),
            _symbol("FDUSDUSDT", "FDUSD"),
            _symbol("BTCUPUSDT", "BTCUP"),
            _symbol("ETHDOWNUSDT", "ETHDOWN"),
            _symbol("XRPUSDT", "XRP", status="BREAK"),
            _symbol("BNBBTC", "BNB", quote="BTC"),
            _symbol("SYRUPUSDT", "SYRUP"),
        ]
    }
    tickers = [
        {"symbol": "BTCUSDT", "quoteVolume": "100"},
        {"symbol": "ETHUSDT", "quoteVolume": "300"},
        {"symbol": "JUPUSDT", "quoteVolume": "50"},
        {"symbol": "SOLUSDT", "quoteVolume": "200"},
        {"symbol": "USDCUSDT", "quoteVolume": "99999"},
        {"symbol": "FDUSDUSDT", "quoteVolume": "99998"},
        {"symbol": "BTCUPUSDT", "quoteVolume": "99997"},
        {"symbol": "ETHDOWNUSDT", "quoteVolume": "99996"},
        {"symbol": "XRPUSDT", "quoteVolume": "99995"},
        {"symbol": "BNBBTC", "quoteVolume": "99994"},
        {"symbol": "SYRUPUSDT", "quoteVolume": "40"},
    ]
    picked = select_universe(exchange, tickers, config)
    assert picked["symbol"].tolist() == ["ETHUSDT", "SOLUSDT"]
    assert picked["rank"].tolist() == [1, 2]
    assert picked["base_asset"].tolist() == ["ETH", "SOL"]

    wider = select_universe(exchange, tickers, replace(config, universe_size=10))
    assert wider["symbol"].tolist() == ["ETHUSDT", "SOLUSDT", "BTCUSDT", "JUPUSDT", "SYRUPUSDT"]
    assert "USDCUSDT" not in set(wider["symbol"])
    assert "FDUSDUSDT" not in set(wider["symbol"])
    assert "BTCUPUSDT" not in set(wider["symbol"])
    assert "ETHDOWNUSDT" not in set(wider["symbol"])
    assert "XRPUSDT" not in set(wider["symbol"])
    assert "BNBBTC" not in set(wider["symbol"])
