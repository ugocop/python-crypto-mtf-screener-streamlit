"""Public Binance REST client. No API key.

Tries https://api.binance.com first. On a connection error, a 10s timeout,
or HTTP 451 / 403, retries the same request on https://data-api.binance.vision.
HTTP 429 waits for Retry-After (or 60s) and retries once, then stops.
"""

from __future__ import annotations

import time
from typing import Callable

import requests

PRIMARY_HOST = "https://api.binance.com"
FALLBACK_HOST = "https://data-api.binance.vision"
DEFAULT_HOSTS = (PRIMARY_HOST, FALLBACK_HOST)

Fetch = Callable[[str, str, dict | None], tuple]


class BinanceError(Exception):
    """A public Binance request failed and should stop the run."""


class FallbackNeeded(Exception):
    """The current host cannot serve this request; try the other host."""


def retry_after_seconds(headers) -> float:
    raw = None
    if headers is not None:
        getter = getattr(headers, "get", None)
        if callable(getter):
            raw = getter("Retry-After")
            if raw is None:
                raw = getter("retry-after")
    if raw is None or raw == "":
        return 60.0
    try:
        return max(float(raw), 0.0)
    except (TypeError, ValueError):
        return 60.0


def _error_payload(payload) -> str | None:
    if isinstance(payload, dict) and isinstance(payload.get("code"), int) and payload["code"] < 0:
        return f"{payload.get('code')}: {payload.get('msg')}"
    return None


class BinanceClient:
    def __init__(
        self,
        fetch: Fetch | None = None,
        hosts: tuple[str, ...] | list[str] | None = None,
        sleeper: Callable[[float], None] | None = None,
        timeout: float = 10.0,
    ):
        self.fetch = fetch
        self.hosts = list(hosts or DEFAULT_HOSTS)
        self.sleeper = sleeper or time.sleep
        self.timeout = timeout
        self.session = requests.Session() if fetch is None else None
        if self.session is not None:
            self.session.headers["User-Agent"] = "python-crypto-mtf-screener"
        self.host_used: str | None = None
        self.hosts_used: list[str] = []
        self.fallback_notes: list[str] = []

    def get_json(self, path: str, params: dict | None = None):
        if not path.startswith("/"):
            path = "/" + path
        order = list(self.hosts)
        if self.host_used and self.host_used in order:
            order = [self.host_used] + [host for host in order if host != self.host_used]
        errors: list[str] = []
        for host in order:
            try:
                payload = self._request_with_retry(host, path, params)
            except FallbackNeeded as exc:
                note = f"{host}{path}: {exc}"
                errors.append(note)
                self.fallback_notes.append(note)
                continue
            self.host_used = host
            if host not in self.hosts_used:
                self.hosts_used.append(host)
            return payload
        detail = "; ".join(errors) if errors else "no hosts configured"
        raise BinanceError(f"Binance request failed on every host for {path}. {detail}")

    def _request_with_retry(self, host: str, path: str, params: dict | None):
        for attempt in (1, 2):
            status, headers, payload = self._once(host, path, params)
            if status == 429:
                if attempt == 2:
                    raise BinanceError(
                        f"Binance rate limit (HTTP 429) on {host}{path} after one retry. Stop."
                    )
                wait = retry_after_seconds(headers)
                self.sleeper(wait)
                continue
            if status in (403, 451):
                raise FallbackNeeded(f"HTTP {status}")
            if status >= 400:
                raise BinanceError(f"Binance HTTP {status} on {host}{path}: {str(payload)[:300]}")
            problem = _error_payload(payload)
            if problem:
                raise BinanceError(f"Binance error on {host}{path}: {problem}")
            return payload
        raise BinanceError(f"Binance request failed on {host}{path}")

    def _once(self, host: str, path: str, params: dict | None):
        if self.fetch is not None:
            try:
                status, headers, payload = self.fetch(host, path, params)
            except (requests.ConnectionError, requests.Timeout, TimeoutError) as exc:
                raise FallbackNeeded(f"connection error: {exc}") from exc
            return status, headers or {}, payload
        assert self.session is not None
        url = host.rstrip("/") + path
        try:
            response = self.session.get(url, params=params or {}, timeout=self.timeout)
        except (requests.ConnectionError, requests.Timeout) as exc:
            raise FallbackNeeded(f"connection error: {exc}") from exc
        try:
            payload = response.json()
        except ValueError as exc:
            raise BinanceError(
                f"Binance returned non-JSON from {host}{path} (HTTP {response.status_code})"
            ) from exc
        return response.status_code, response.headers, payload
