"""Plotly candlestick for one symbol: EMA50, EMA200, pullback and volume-spike markers."""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from screener.conditions import is_volume_spike, pullback_long, pullback_short
from screener.config import Config
from screener.indicators import ema, volume_median


def build_symbol_chart(
    bars: pd.DataFrame,
    *,
    symbol: str,
    timeframe: str,
    scan_time: pd.Timestamp,
    show_vline: bool,
    config: Config,
) -> go.Figure:
    """Last 200 closed bars. Indicators are computed on the full closed series first."""
    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.04,
        row_heights=[0.74, 0.26],
    )
    if bars is None or bars.empty:
        fig.update_layout(title=f"{symbol} {timeframe}: no closed bars", template="plotly_white", height=720)
        return fig

    ordered = bars.sort_values("open_time", kind="mergesort")
    close = ordered["close"].to_numpy(dtype=np.float64)
    high = ordered["high"].to_numpy(dtype=np.float64)
    low = ordered["low"].to_numpy(dtype=np.float64)
    volume = ordered["volume"].to_numpy(dtype=np.float64)
    ema50 = ema(close, config.ema_pullback_len)
    ema200 = ema(close, config.ema_htf_len)
    median = volume_median(volume, config.volume_median_len)

    long_at = []
    short_at = []
    spike_at = []
    for index in range(len(close)):
        if pullback_long(low[index], close[index], ema50[index]):
            long_at.append(index)
        if pullback_short(high[index], close[index], ema50[index]):
            short_at.append(index)
        if is_volume_spike(volume[index], median[index], config.volume_mult):
            spike_at.append(index)

    start = max(0, len(ordered) - 200)
    view = ordered.iloc[start:]
    ema50_view = ema50[start:]
    ema200_view = ema200[start:]
    index_base = start

    fig.add_trace(
        go.Candlestick(
            x=view["open_time"],
            open=view["open"],
            high=view["high"],
            low=view["low"],
            close=view["close"],
            name="Price",
            increasing_line_color="#1f8a4c",
            decreasing_line_color="#d64545",
            increasing_fillcolor="#1f8a4c",
            decreasing_fillcolor="#d64545",
        ),
        row=1,
        col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=view["open_time"],
            y=ema50_view,
            name=f"EMA{config.ema_pullback_len}",
            mode="lines",
            connectgaps=False,
            line={"color": "#ef8a17", "width": 1.6},
        ),
        row=1,
        col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=view["open_time"],
            y=ema200_view,
            name=f"EMA{config.ema_htf_len}",
            mode="lines",
            connectgaps=False,
            line={"color": "#1d4e89", "width": 1.6},
        ),
        row=1,
        col=1,
    )

    def _marker_frame(indexes: list[int], price: np.ndarray, scale: float) -> tuple[list, list]:
        xs = []
        ys = []
        opens = ordered["open_time"].to_numpy()
        for index in indexes:
            if index < index_base:
                continue
            xs.append(opens[index])
            ys.append(float(price[index]) * scale)
        return xs, ys

    long_x, long_y = _marker_frame(long_at, low, 0.9985)
    short_x, short_y = _marker_frame(short_at, high, 1.0015)
    if long_x:
        fig.add_trace(
            go.Scatter(
                x=long_x,
                y=long_y,
                name="EMA50 pullback long",
                mode="markers",
                marker={"symbol": "triangle-up", "size": 9, "color": "#1f8a4c"},
            ),
            row=1,
            col=1,
        )
    if short_x:
        fig.add_trace(
            go.Scatter(
                x=short_x,
                y=short_y,
                name="EMA50 pullback short",
                mode="markers",
                marker={"symbol": "triangle-down", "size": 9, "color": "#d64545"},
            ),
            row=1,
            col=1,
        )

    fig.add_trace(
        go.Bar(
            x=view["open_time"],
            y=view["volume"],
            name="Volume",
            marker_color="#90a4ae",
        ),
        row=2,
        col=1,
    )
    spike_x, spike_y = _marker_frame(spike_at, volume, 1.0)
    if spike_x:
        fig.add_trace(
            go.Scatter(
                x=spike_x,
                y=spike_y,
                name="Volume spike",
                mode="markers",
                marker={"symbol": "circle", "size": 7, "color": "#7b1fa2"},
            ),
            row=2,
            col=1,
        )

    if show_vline:
        fig.add_vline(x=scan_time, line_dash="dash", line_color="#546e7a", row=1, col=1)
        fig.add_vline(x=scan_time, line_dash="dash", line_color="#546e7a", row=2, col=1)

    fig.update_layout(
        title={"text": f"{symbol} {timeframe} — last {len(view)} closed bars", "x": 0, "xanchor": "left"},
        template="plotly_white",
        height=760,
        margin={"l": 56, "r": 24, "t": 48, "b": 110},
        legend={
            "orientation": "h",
            "yanchor": "top",
            "y": -0.18,
            "x": 0,
            "xanchor": "left",
        },
        xaxis_rangeslider_visible=False,
        bargap=0.15,
    )
    fig.update_yaxes(title_text="Price", row=1, col=1)
    fig.update_yaxes(title_text="Volume", row=2, col=1)
    return fig
