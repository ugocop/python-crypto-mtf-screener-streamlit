"""Invalid config stops before any output is written."""

from pathlib import Path

from screener import REPO_ROOT
from screener.config import ConfigError, load_config
from screener.__main__ import main


def test_valid_config_weights_and_grades():
    config = load_config()
    assert config.universe_size == 100
    assert abs(sum(config.weights.values()) - 100) < 1e-9
    assert config.grade_a_min > config.grade_b_min > config.grade_c_min
    assert config.alert_min_grade == "A"
    assert config.alert_require_pullback is True
    assert "TRD_GRP_261" in config.tokenized_equity_permissions


def test_invalid_weights_write_nothing(tmp_path, capsys):
    raw = (REPO_ROOT / "config.yaml").read_text(encoding="utf-8")
    bad = raw.replace("htf_1d: 20", "htf_1d: 19")
    path = tmp_path / "config.yaml"
    path.write_text(bad, encoding="utf-8")
    try:
        load_config(path)
    except ConfigError as exc:
        assert "100" in str(exc)
    else:
        raise AssertionError("expected ConfigError")
    code = main(["scan", "--source", "snapshot"], config_path=str(path))
    assert code == 1
    captured = capsys.readouterr()
    assert "100" in captured.err
    assert not (tmp_path / "outputs").exists()
    assert "error:" in captured.err
