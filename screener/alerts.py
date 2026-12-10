"""Telegram-format alerts. Dry-run is the default. Dedupe is per symbol, side, and 15m bar."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable
from urllib.parse import quote

import pandas as pd
import requests

from screener.data import format_clock, format_scan_time, isoformat_utc

Sender = Callable[[str, str, str], None]


def setup_key(symbol: str, side: str, bar_open_time) -> str:
    return f"{symbol} | {side} | {isoformat_utc(bar_open_time)}"


def _band_word(in_band: bool) -> str:
    return "band" if in_band else "outside"


def _ratio_text(value) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "n/a"
    if number == float("inf"):
        return "inf"
    return f"{number:.1f}x"


def _rsi_text(value) -> str:
    try:
        return f"{float(value):.1f}"
    except (TypeError, ValueError):
        return "n/a"


def format_alert_message(alert: dict) -> str:
    """Plain-text Telegram message. One alert, seven lines."""
    side = str(alert["side"]).upper()
    score = alert["score"]
    score_text = str(int(score)) if float(score) == int(score) else f"{float(score):.1f}"
    bar_open = pd.Timestamp(alert["bar_open_time_15m"])
    closed_at = bar_open + pd.Timedelta(minutes=15)
    lines = [
        f"[Screener] {alert['symbol']} {side} grade {alert['grade']} score {score_text}",
        f"Scan {format_scan_time(alert['scan_time'])} | 15m bar closed {format_clock(closed_at)}",
        f"1D trend: {alert['trend_1d']} | 4h trend: {alert['trend_4h']}",
        f"1h EMA50 pullback: {alert['pullback_1h']} | 15m EMA50 pullback: {alert['pullback_15m']}",
        (
            f"1h RSI14: {_rsi_text(alert['rsi_1h'])} ({_band_word(bool(alert['rsi_band_1h']))}) | "
            f"15m RSI14: {_rsi_text(alert['rsi_15m'])} ({_band_word(bool(alert['rsi_band_15m']))})"
        ),
        (
            f"1h volume: {_ratio_text(alert['volume_ratio_1h'])} median | "
            f"15m volume: {_ratio_text(alert['volume_ratio_15m'])} median"
        ),
        "Alert-only coding sample. Not trading advice.",
    ]
    return "\n".join(lines)


def sanitize(text: str, token: str | None) -> str:
    if not text or not token:
        return text
    cleaned = text.replace(token, "<redacted>")
    encoded = quote(token, safe="")
    if encoded and encoded != token:
        cleaned = cleaned.replace(encoded, "<redacted>")
    return cleaned


def telegram_send(text: str, token: str, chat_id: str) -> None:
    """POST sendMessage. The token is not included in any exception text."""
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        response = requests.post(url, json={"chat_id": chat_id, "text": text}, timeout=10)
    except requests.RequestException as exc:
        raise RuntimeError(sanitize(str(exc), token)) from None
    if response.status_code != 200:
        body = sanitize(response.text[:500], token)
        raise RuntimeError(f"Telegram HTTP {response.status_code}: {body}")


def _load_state(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Could not read alert state {path}: {exc}") from exc
    keys = payload.get("keys", []) if isinstance(payload, dict) else []
    return {str(key) for key in keys}


def _save_state(path: Path, keys: set[str]) -> None:
    payload = {"keys": sorted(keys)}
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _append(path: Path, text: str) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(text)
        if not text.endswith("\n"):
            handle.write("\n")
        handle.write("\n")


def _conditions_payload(alert: dict) -> dict:
    raw = alert.get("conditions")
    if isinstance(raw, dict):
        return raw
    return {
        "trend_1d": alert.get("trend_1d"),
        "trend_4h": alert.get("trend_4h"),
        "pullback_1h": alert.get("pullback_1h"),
        "pullback_15m": alert.get("pullback_15m"),
        "rsi_1h": alert.get("rsi_1h"),
        "rsi_15m": alert.get("rsi_15m"),
        "rsi_band_1h": alert.get("rsi_band_1h"),
        "rsi_band_15m": alert.get("rsi_band_15m"),
        "volume_ratio_1h": alert.get("volume_ratio_1h"),
        "volume_ratio_15m": alert.get("volume_ratio_15m"),
    }


def _json_ready(value):
    if isinstance(value, float):
        if value == float("inf"):
            return "inf"
        if value == float("-inf"):
            return "-inf"
        if value != value:
            return None
        return value
    if isinstance(value, dict):
        return {str(key): _json_ready(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_ready(item) for item in value]
    return value


def peek_alert_counts(candidates: list[dict], output_dir: str | Path) -> dict:
    """Count new versus already-alerted keys without writing logs or state."""
    state_path = Path(output_dir) / "alert_state.json"
    keys = _load_state(state_path) if state_path.is_file() else set()
    new = 0
    duplicate = 0
    for alert in candidates:
        key = setup_key(alert["symbol"], alert["side"], alert["bar_open_time_15m"])
        if key in keys:
            duplicate += 1
        else:
            new += 1
    return {
        "alerts_new": new,
        "alerts_duplicate": duplicate,
        "alerts_sent": 0,
        "messages": [],
    }


def process_alerts(
    candidates: list[dict],
    output_dir: str | Path,
    *,
    send: bool = False,
    token: str | None = None,
    chat_id: str | None = None,
    sender: Sender | None = None,
    reset: bool = False,
) -> dict:
    """Append new alerts and skip keys already stored in alert_state.json.

    Real Telegram sends happen only when `send` is true and both token and chat id
    are present. A failed send is recorded and does not stop the remaining alerts.
    """
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    state_path = directory / "alert_state.json"
    log_path = directory / "alerts.log"
    jsonl_path = directory / "alerts.jsonl"
    keys = set() if reset else _load_state(state_path)
    if sender is None:
        sender = telegram_send

    do_send = bool(send and token and chat_id)
    if send and not do_send:
        print("Telegram send skipped: set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID, and pass --send.")

    new = 0
    duplicate = 0
    sent_count = 0
    messages: list[str] = []

    for alert in candidates:
        key = setup_key(alert["symbol"], alert["side"], alert["bar_open_time_15m"])
        if key in keys:
            duplicate += 1
            line = f"duplicate skipped: {key}"
            print(line)
            _append(log_path, line)
            continue

        text = format_alert_message(alert)
        sent = False
        error = None
        if do_send:
            try:
                sender(text, token or "", chat_id or "")
                sent = True
                sent_count += 1
            except Exception as exc:
                sent = False
                error = sanitize(str(exc), token)
                print(f"send failed for {alert['symbol']}: {error}")

        record = {
            "scan_time": isoformat_utc(alert["scan_time"]),
            "symbol": alert["symbol"],
            "side": alert["side"],
            "grade": alert["grade"],
            "score": int(alert["score"]) if float(alert["score"]) == int(alert["score"]) else alert["score"],
            "bar_open_time_15m": isoformat_utc(alert["bar_open_time_15m"]),
            "setup_key": key,
            "conditions": _json_ready(_conditions_payload(alert)),
            "sent": sent,
        }
        if error:
            record["error"] = error
        _append(log_path, text)
        with jsonl_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, separators=(",", ":")) + "\n")
        keys.add(key)
        new += 1
        messages.append(text)
        print(f"alert {alert['symbol']} {str(alert['side']).upper()} grade {alert['grade']} score {record['score']}")

    _save_state(state_path, keys)
    return {
        "alerts_new": new,
        "alerts_duplicate": duplicate,
        "alerts_sent": sent_count,
        "messages": messages,
    }
