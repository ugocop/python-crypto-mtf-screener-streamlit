"""Load and validate config.yaml. Invalid config raises before any output is written."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from screener import REPO_ROOT, TIMEFRAMES, WEIGHT_KEYS


class ConfigError(Exception):
    """The config file is missing or does not match the screener rules."""


@dataclass
class Config:
    source: str
    snapshot_dir: str
    universe_size: int
    stablecoin_bases: list[str]
    leveraged_suffixes: list[str]
    timeframes: list[str]
    bars: dict[str, int]
    ema_htf_len: int
    ema_pullback_len: int
    slope_lookback: int
    rsi_len: int
    rsi_band_low: float
    rsi_band_high: float
    volume_median_len: int
    volume_mult: float
    min_bars: int
    weights: dict[str, float]
    grade_a_min: float
    grade_b_min: float
    grade_c_min: float
    alert_min_grade: str
    alert_require_pullback: bool
    tokenized_equity_permissions: list[str]
    output_dir: str


def _abs(path: str) -> str:
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = REPO_ROOT / candidate
    return str(candidate)


def _positive_int(value, key: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{key} must be a positive integer, got {value!r}")
    if float(value) != int(value) or int(value) <= 0:
        raise ConfigError(f"{key} must be a positive integer, got {value!r}")
    return int(value)


def _number(value, key: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{key} must be a number, got {value!r}")
    return float(value)


def _string_list(value, key: str) -> list[str]:
    if not isinstance(value, list) or not value or not all(isinstance(item, str) and item for item in value):
        raise ConfigError(f"{key} must be a non-empty list of strings")
    return list(value)


def load_config(path: str | Path | None = None) -> Config:
    config_path = Path(path) if path else REPO_ROOT / "config.yaml"
    if not config_path.is_file():
        raise ConfigError(f"Config file not found: {config_path}")
    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"Could not parse {config_path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{config_path} must be a YAML mapping")

    def need(key: str):
        if key not in raw:
            raise ConfigError(f"config missing key: {key}")
        return raw[key]

    source = need("source")
    if source not in ("snapshot", "live"):
        raise ConfigError(f"source must be 'snapshot' or 'live', got {source!r}")

    universe_size = _positive_int(need("universe_size"), "universe_size")
    if not 1 <= universe_size <= 300:
        raise ConfigError(f"universe_size must be between 1 and 300, got {universe_size}")

    timeframes = _string_list(need("timeframes"), "timeframes")
    if set(timeframes) != set(TIMEFRAMES):
        raise ConfigError(f"timeframes must be {', '.join(TIMEFRAMES)}, got {timeframes}")

    bars = {
        "15m": _positive_int(need("bars_15m"), "bars_15m"),
        "1h": _positive_int(need("bars_1h"), "bars_1h"),
        "4h": _positive_int(need("bars_4h"), "bars_4h"),
        "1D": _positive_int(need("bars_1d"), "bars_1d"),
    }
    for key, limit in bars.items():
        if limit > 1000:
            raise ConfigError(f"bars for {key} must be at most 1000 (one Binance kline request), got {limit}")

    rsi_band_low = _number(need("rsi_band_low"), "rsi_band_low")
    rsi_band_high = _number(need("rsi_band_high"), "rsi_band_high")
    if not (0 < rsi_band_low < rsi_band_high < 100):
        raise ConfigError(
            f"rsi bands must satisfy 0 < rsi_band_low < rsi_band_high < 100, "
            f"got {rsi_band_low} and {rsi_band_high}"
        )

    volume_mult = _number(need("volume_mult"), "volume_mult")
    if volume_mult <= 0:
        raise ConfigError(f"volume_mult must be > 0, got {volume_mult}")

    weights_raw = need("weights")
    if not isinstance(weights_raw, dict):
        raise ConfigError("weights must be a mapping")
    unknown = [key for key in weights_raw if key not in WEIGHT_KEYS]
    missing = [key for key in WEIGHT_KEYS if key not in weights_raw]
    if missing:
        raise ConfigError(f"weights missing keys: {', '.join(missing)}")
    if unknown:
        raise ConfigError(f"unknown weight keys: {', '.join(unknown)}")
    weights = {key: _number(weights_raw[key], f"weights.{key}") for key in WEIGHT_KEYS}
    if any(value < 0 for value in weights.values()):
        raise ConfigError("weights must be >= 0")
    total = sum(weights.values())
    if abs(total - 100) > 1e-9:
        raise ConfigError(f"weights must sum to 100, got {total}")

    grade_a = _number(need("grade_a_min"), "grade_a_min")
    grade_b = _number(need("grade_b_min"), "grade_b_min")
    grade_c = _number(need("grade_c_min"), "grade_c_min")
    if not (grade_a > grade_b > grade_c):
        raise ConfigError(
            f"grade thresholds must satisfy grade_a_min > grade_b_min > grade_c_min, "
            f"got {grade_a}, {grade_b}, {grade_c}"
        )

    if "alert_min_grade" in raw and "alert_rule" not in raw:
        raise ConfigError("alert_min_grade was replaced by alert_rule: {min_grade, require_pullback}")
    alert_rule = need("alert_rule")
    if not isinstance(alert_rule, dict):
        raise ConfigError("alert_rule must be a mapping with min_grade and require_pullback")
    alert_min_grade = alert_rule.get("min_grade")
    if alert_min_grade not in ("A", "B", "C"):
        raise ConfigError(f"alert_rule.min_grade must be A, B, or C, got {alert_min_grade!r}")
    require_pullback = alert_rule.get("require_pullback")
    if not isinstance(require_pullback, bool):
        raise ConfigError(
            f"alert_rule.require_pullback must be true or false, got {require_pullback!r}"
        )
    equity_permissions = raw.get("tokenized_equity_permissions", [])
    if equity_permissions is None:
        equity_permissions = []
    if not isinstance(equity_permissions, list) or not all(
        isinstance(item, str) and item for item in equity_permissions
    ):
        raise ConfigError("tokenized_equity_permissions must be a list of strings")

    return Config(
        source=source,
        snapshot_dir=_abs(str(need("snapshot_dir"))),
        universe_size=universe_size,
        stablecoin_bases=_string_list(need("stablecoin_bases"), "stablecoin_bases"),
        leveraged_suffixes=_string_list(need("leveraged_suffixes"), "leveraged_suffixes"),
        timeframes=list(TIMEFRAMES),
        bars=bars,
        ema_htf_len=_positive_int(need("ema_htf_len"), "ema_htf_len"),
        ema_pullback_len=_positive_int(need("ema_pullback_len"), "ema_pullback_len"),
        slope_lookback=_positive_int(need("slope_lookback"), "slope_lookback"),
        rsi_len=_positive_int(need("rsi_len"), "rsi_len"),
        rsi_band_low=rsi_band_low,
        rsi_band_high=rsi_band_high,
        volume_median_len=_positive_int(need("volume_median_len"), "volume_median_len"),
        volume_mult=volume_mult,
        min_bars=_positive_int(need("min_bars"), "min_bars"),
        weights=weights,
        grade_a_min=grade_a,
        grade_b_min=grade_b,
        grade_c_min=grade_c,
        alert_min_grade=alert_min_grade,
        alert_require_pullback=require_pullback,
        tokenized_equity_permissions=list(equity_permissions),
        output_dir=_abs(str(need("output_dir"))),
    )
