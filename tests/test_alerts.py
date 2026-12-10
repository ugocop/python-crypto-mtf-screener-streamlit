"""Dedupe, dry-run default, and the injected sender."""

import json
from pathlib import Path

import requests

from screener.alerts import format_alert_message, process_alerts

TOKEN = "123456:TESTTOKEN-NOT-REAL"


def _alert(bar="2026-12-10T14:00:00+00:00", grade="B", score=60):
    return {
        "scan_time": "2026-12-10T14:15:00+00:00",
        "symbol": "SOLUSDT",
        "side": "long",
        "grade": grade,
        "score": score,
        "bar_open_time_15m": bar,
        "trend_1d": "bull",
        "trend_4h": "bull",
        "pullback_1h": "yes",
        "pullback_15m": "yes",
        "rsi_1h": 52.3,
        "rsi_15m": 47.8,
        "rsi_band_1h": True,
        "rsi_band_15m": True,
        "volume_ratio_1h": 2.1,
        "volume_ratio_15m": 1.3,
    }


def test_message_matches_telegram_layout():
    text = format_alert_message(_alert(grade="A", score=85))
    assert text == "\n".join(
        [
            "[Screener] SOLUSDT LONG grade A score 85",
            "Scan 2026-12-10 14:15 UTC | 15m bar closed 14:15 UTC",
            "1D trend: bull | 4h trend: bull",
            "1h EMA50 pullback: yes | 15m EMA50 pullback: yes",
            "1h RSI14: 52.3 (band) | 15m RSI14: 47.8 (band)",
            "1h volume: 2.1x median | 15m volume: 1.3x median",
            "Alert-only coding sample. Not trading advice.",
        ]
    )


def test_dedupe_same_bar_new_bar_and_grade_change(tmp_path):
    first = process_alerts([_alert(grade="B")], tmp_path, send=False)
    assert first["alerts_new"] == 1
    assert first["alerts_duplicate"] == 0

    second = process_alerts([_alert(grade="B")], tmp_path, send=False)
    assert second["alerts_new"] == 0
    assert second["alerts_duplicate"] == 1

    nxt = process_alerts([_alert(bar="2026-12-10T14:15:00+00:00", grade="A", score=80)], tmp_path, send=False)
    assert nxt["alerts_new"] == 1

    same_bar_higher_grade = process_alerts([_alert(grade="A", score=85)], tmp_path, send=False)
    assert same_bar_higher_grade["alerts_new"] == 0
    assert same_bar_higher_grade["alerts_duplicate"] == 1

    log = (tmp_path / "alerts.log").read_text(encoding="utf-8")
    assert log.count("[Screener] SOLUSDT") == 2
    assert "duplicate skipped:" in log
    state = json.loads((tmp_path / "alert_state.json").read_text(encoding="utf-8"))
    assert len(state["keys"]) == 2


def test_dry_run_makes_no_http_call(tmp_path, monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("requests.post must not be called in dry-run")

    monkeypatch.setattr(requests, "post", boom)
    calls = []
    result = process_alerts(
        [_alert()],
        tmp_path,
        send=False,
        token=TOKEN,
        chat_id="99",
        sender=lambda *args: calls.append(args),
    )
    assert result["alerts_new"] == 1
    assert result["alerts_sent"] == 0
    assert calls == []
    assert "[Screener] SOLUSDT" in (tmp_path / "alerts.log").read_text(encoding="utf-8")
    record = json.loads((tmp_path / "alerts.jsonl").read_text(encoding="utf-8").strip())
    assert record["sent"] is False
    assert record["symbol"] == "SOLUSDT"
    assert record["setup_key"].startswith("SOLUSDT | long |")


def test_send_calls_injected_sender_once_and_hides_token(tmp_path):
    seen = []

    def sender(text, token, chat_id):
        seen.append((text, token, chat_id))
        raise RuntimeError(f"failed at https://api.telegram.org/bot{token}/sendMessage")

    alert = _alert(grade="A", score=85)
    expected = format_alert_message(alert)
    result = process_alerts(
        [alert],
        tmp_path,
        send=True,
        token=TOKEN,
        chat_id="4242",
        sender=sender,
    )
    assert result["alerts_sent"] == 0
    assert len(seen) == 1
    assert seen[0][0] == expected
    assert seen[0][1] == TOKEN
    assert seen[0][2] == "4242"
    for path in Path(tmp_path).iterdir():
        assert TOKEN not in path.read_text(encoding="utf-8")
    record = json.loads((tmp_path / "alerts.jsonl").read_text(encoding="utf-8").strip())
    assert record["sent"] is False
    assert "error" in record
    assert TOKEN not in record["error"]


def test_successful_send_marks_sent(tmp_path):
    seen = []

    def sender(text, token, chat_id):
        seen.append(text)

    alert = _alert()
    result = process_alerts([alert], tmp_path, send=True, token=TOKEN, chat_id="1", sender=sender)
    assert result["alerts_sent"] == 1
    assert seen == [format_alert_message(alert)]
    record = json.loads((tmp_path / "alerts.jsonl").read_text(encoding="utf-8").strip())
    assert record["sent"] is True
    assert TOKEN not in (tmp_path / "alerts.jsonl").read_text(encoding="utf-8")
