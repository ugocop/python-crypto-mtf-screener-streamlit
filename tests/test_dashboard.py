"""Streamlit AppTest on the committed snapshot. No Telegram calls."""

import pandas as pd

from screener import REPO_ROOT
from screener.config import load_config


def test_dashboard_loads_and_grade_filter_reduces_rows():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=180)
    app.run(timeout=180)
    if app.exception:
        raise AssertionError(app.exception[0].value)

    frames = [element.value for element in app.dataframe]
    table = next(frame for frame in frames if "rank" in frame.columns and "symbol" in frame.columns)
    universe = pd.read_csv(Path_universe())
    assert len(table) == len(universe)
    assert len(table) > 0
    assert "grade" in table.columns

    grade_box = next(box for box in app.sidebar.selectbox if "grade" in box.label.lower())
    grade_box.set_value("A")
    app.run(timeout=180)
    if app.exception:
        raise AssertionError(app.exception[0].value)
    filtered = next(
        element.value
        for element in app.dataframe
        if "rank" in element.value.columns and "symbol" in element.value.columns
    )
    assert len(filtered) < len(table)
    if len(filtered):
        assert set(filtered["grade"].dropna().unique()).issubset({"A"})


def test_page_load_does_not_rewrite_alert_files():
    from streamlit.testing.v1 import AppTest

    log_path = REPO_ROOT / "outputs" / "alerts.log"
    state_path = REPO_ROOT / "outputs" / "alert_state.json"
    before_log = log_path.read_bytes()
    before_state = state_path.read_bytes()
    app = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=180)
    app.run(timeout=180)
    if app.exception:
        raise AssertionError(app.exception[0].value)
    assert log_path.read_bytes() == before_log
    assert state_path.read_bytes() == before_state
    captions = [element.value for element in app.caption]
    assert any("already alerted" in text for text in captions)


def Path_universe():
    config = load_config()
    from pathlib import Path

    return Path(config.snapshot_dir) / "universe.csv"
