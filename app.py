"""Streamlit dashboard. Uses the same scan code as the CLI."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from screener import DISCLAIMER
from screener.binance import BinanceError
from screener.chart import build_symbol_chart
from screener.conditions import evaluate_symbol
from screener.config import ConfigError, load_config
from screener.data import DataError, format_scan_time
from screener.scan import filter_view, run_scan
from screener.scoring import condition_lines, score_symbol

st.set_page_config(
    page_title="Python Multi-Timeframe Crypto Screener + Streamlit Dashboard",
    layout="wide",
)
st.markdown(
    """
    <style>
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}
    </style>
    """,
    unsafe_allow_html=True,
)
st.title("Python Multi-Timeframe Crypto Screener + Streamlit Dashboard")


def _color_grade(value: str) -> str:
    colors = {
        "A": "background-color: #1f8a4c; color: white",
        "B": "background-color: #f0a202; color: #1a1a1a",
        "C": "background-color: #c5c9ce; color: #1a1a1a",
    }
    return colors.get(value, "")


def _style(frame: pd.DataFrame):
    styled = frame.style.map(_color_grade, subset=["grade"])
    return styled.format(
        {
            "score": "{:.0f}",
            "long_score": "{:.0f}",
            "short_score": "{:.0f}",
            "1h RSI14": "{:.2f}",
            "15m RSI14": "{:.2f}",
            "1h vol x median": "{:.2f}",
            "15m vol x median": "{:.2f}",
            "quote_volume_24h": "{:,.0f}",
        },
        na_rep="",
    )


try:
    config = load_config()
except ConfigError as exc:
    st.error(str(exc))
    st.stop()

with st.sidebar:
    st.header("Scan")
    if "source_choice" not in st.session_state:
        st.session_state.source_choice = config.source if config.source in ("snapshot", "live") else "snapshot"
    source = st.selectbox("Data source", ["snapshot", "live"], key="source_choice")
    as_of = st.text_input("Scan time T override (UTC ISO)", value="", key="as_of")
    side = st.selectbox("Side", ["all", "long", "short", "none"], key="side_filter")
    minimum_grade = st.selectbox("Minimum grade", ["all", "A", "B", "C"], key="grade_filter")
    search = st.text_input("Symbol search", value="", key="search")
    run_clicked = st.button("Run scan", key="run_scan")

need_scan = run_clicked or "payload" not in st.session_state
if need_scan:
    try:
        payload = run_scan(
            config,
            source=source,
            as_of=as_of.strip() or None,
            send=False,
            write_outputs=False,
        )
    except (ConfigError, DataError, BinanceError, ValueError) as exc:
        st.error(str(exc))
        st.stop()
    st.session_state.payload = payload

payload = st.session_state.payload
st.sidebar.caption(f"Scan time T: {format_scan_time(payload.scan_time)}")
st.caption(
    f"Scan {format_scan_time(payload.scan_time)} · source {payload.source} · "
    f"{payload.summary['symbols_total']} symbols · "
    f"{payload.summary['symbols_scanned']} scored · "
    f"{payload.summary['alerts_new']} new, {payload.summary['alerts_duplicate']} already alerted"
)

view = filter_view(payload.results, side=side, minimum_grade=minimum_grade, search=search)
st.subheader("Ranked symbols")
st.caption(
    f"Showing {len(view)} of {len(payload.results)}. "
    "Filters change this view only. Grades: A green, B amber, C grey."
)
st.dataframe(_style(view), hide_index=True, height=520, use_container_width=True)
st.download_button(
    "Download CSV",
    data=view.to_csv(index=False),
    file_name="scan_results_filtered.csv",
    mime="text/csv",
)

st.subheader("Chart")
symbols = payload.results["symbol"].tolist()
if symbols:
    chart_symbol = st.selectbox("Symbol", symbols, key="chart_symbol")
    if "chart_tf" not in st.session_state:
        st.session_state.chart_tf = "1h"
    chart_tf = st.selectbox("Timeframe", ["15m", "1h", "4h", "1D"], key="chart_tf")
    left, right = st.columns([3, 1], gap="large")
    bars = payload.klines[chart_tf]
    symbol_bars = bars.loc[bars["symbol"] == chart_symbol] if not bars.empty else bars
    figure = build_symbol_chart(
        symbol_bars,
        symbol=chart_symbol,
        timeframe=chart_tf,
        scan_time=payload.scan_time,
        show_vline=bool(payload.has_bars_after_t.get(chart_tf)),
        config=payload.config,
    )
    with left:
        st.plotly_chart(figure, use_container_width=True)
    with right:
        st.markdown("**Conditions**")
        row = payload.results.loc[payload.results["symbol"] == chart_symbol].iloc[0]
        if row["status"] != "ok":
            st.write("insufficient_history. This symbol is not scored and is not alerted.")
        else:
            groups = {}
            ready = True
            for timeframe, frame in payload.klines.items():
                part = frame.loc[frame["symbol"] == chart_symbol]
                if part.empty:
                    ready = False
                    break
                groups[timeframe] = part
            if not ready:
                st.write("Closed bars are missing for at least one timeframe.")
            else:
                flags = evaluate_symbol(groups, payload.config)
                scored = score_symbol(flags, payload.config)
                for line in condition_lines(flags, scored):
                    st.write(line)
                st.write(f"Shown side: {row['side'] or 'none'} · grade {row['grade'] or '—'}")
else:
    st.write("No symbols in this scan.")

st.subheader("Alerts")
st.caption("This scan writes the dry-run log. A Telegram send happens only from the CLI with --send and both env vars.")
if payload.alert_messages:
    for message in payload.alert_messages:
        st.code(message, language=None)
else:
    st.write("No new alerts for this scan.")

log_path = Path(payload.config.output_dir) / "alerts.log"
st.caption("Last lines of outputs/alerts.log")
if log_path.is_file():
    lines = log_path.read_text(encoding="utf-8").splitlines()
    st.code("\n".join(lines[-80:]), language=None)
else:
    st.write("alerts.log is empty.")

st.divider()
st.markdown(DISCLAIMER)
