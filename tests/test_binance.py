"""Host fallback and the single HTTP 429 retry."""

import requests

from screener.binance import PRIMARY_HOST, FALLBACK_HOST, BinanceClient, BinanceError


def test_connection_error_on_primary_uses_vision_host():
    seen = []

    def fetch(host, path, params):
        seen.append(host)
        if host == PRIMARY_HOST:
            raise requests.ConnectionError("primary unreachable")
        assert host == FALLBACK_HOST
        return 200, {}, {"symbols": [{"symbol": "BTCUSDT"}]}

    client = BinanceClient(fetch=fetch)
    payload = client.get_json("/api/v3/exchangeInfo")
    assert payload["symbols"][0]["symbol"] == "BTCUSDT"
    assert seen[0] == PRIMARY_HOST
    assert client.host_used == FALLBACK_HOST

    payload = client.get_json("/api/v3/ping")
    assert payload["symbols"][0]["symbol"] == "BTCUSDT"
    assert all(host == FALLBACK_HOST for host in seen[1:])


def test_http_403_falls_back():
    def fetch(host, path, params):
        if host == PRIMARY_HOST:
            return 403, {}, {"code": 0, "msg": "restricted"}
        return 200, {}, {"ok": True}

    client = BinanceClient(fetch=fetch)
    assert client.get_json("/api/v3/ping") == {"ok": True}
    assert client.host_used == FALLBACK_HOST


def test_429_retries_once_then_stops():
    calls = {"n": 0}
    waits = []

    def fetch(host, path, params):
        calls["n"] += 1
        return 429, {"Retry-After": "7"}, {"code": -1003, "msg": "too many"}

    client = BinanceClient(fetch=fetch, hosts=[PRIMARY_HOST], sleeper=waits.append)
    try:
        client.get_json("/api/v3/klines")
    except BinanceError as exc:
        assert "429" in str(exc)
        assert "after one retry" in str(exc)
    else:
        raise AssertionError("expected the rate-limit error")
    assert calls["n"] == 2
    assert waits == [7.0]


def test_429_then_success():
    calls = {"n": 0}

    def fetch(host, path, params):
        calls["n"] += 1
        if calls["n"] == 1:
            return 429, {"Retry-After": "1"}, {}
        return 200, {}, [1, 2, 3]

    client = BinanceClient(fetch=fetch, hosts=[PRIMARY_HOST], sleeper=lambda _seconds: None)
    assert client.get_json("/api/v3/klines", {"symbol": "BTCUSDT"}) == [1, 2, 3]
    assert calls["n"] == 2
