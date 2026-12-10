# Python Multi-Timeframe Crypto Screener + Streamlit Dashboard

## What this is

A Python multi-timeframe crypto screener with a Streamlit dashboard and Telegram-format alerts. It scans the top Binance USDT spot pairs on 15m, 1h, 4h, and 1D, scores each symbol long and short from closed bars only, and ranks them. This is a coding showcase for the Python offer. It is alert-only.

## Features

- One shared rule set in `config.yaml`, applied to the top 100 Binance USDT spot pairs on 15m, 1h, 4h, and 1D.
- A ranked table with grade colours, side and grade filters, symbol search, and CSV export.
- A Plotly candlestick per symbol with EMA50, EMA200, EMA50 pullback markers, and volume-spike dots.
- Telegram-format alerts written to a dry-run log, deduplicated per symbol, side, and 15m bar. An alert is sent only when the shown side is grade A and the EMA50 pullback scored on 1h or 15m. A real send happens only when `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` are set and the CLI is run with `--send`.
- Closed bars only. A higher-timeframe bar is used only after it closes. Appending later bars does not change the score at an earlier scan time.
- A committed data snapshot so scans, pytest, and the screenshots run offline. Two snapshot scans at the same time produce the same `scan_results.csv`.

## Setup guide

Python 3.11 or newer. From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m screener scan
streamlit run app.py
pytest -q
```

`python -m screener scan` reads `config.yaml`, loads `data/snapshot/`, and writes `outputs/`. The default source is `snapshot`. `--source live` downloads a fresh universe and candles from the public Binance REST API (no API key). `--as-of 2026-12-10T14:15:00Z` sets the scan time `T`. When `--as-of` is omitted, a snapshot scan uses the latest 15m close in the snapshot, and a live scan uses the current UTC time.

`python -m screener snapshot` downloads the public candles again and replaces `data/snapshot/`. The first host is `https://api.binance.com`. On a connection error, a 10 second timeout, or HTTP 451 / 403, the client retries on `https://data-api.binance.vision`.

Alerts are dry-run unless you opt in:

```bash
export TELEGRAM_BOT_TOKEN=your_token
export TELEGRAM_CHAT_ID=your_chat_id
python -m screener scan --send
```

The token is not written to the log, the JSONL file, or this README. `--reset-alerts` clears `outputs/alert_state.json` so the same setup can be logged again. It does not delete `alerts.log`.

## Screener rules

The universe is not hard-coded. It is the top `universe_size` Binance spot symbols with quote asset USDT and status TRADING, sorted by 24h quote volume, after the exclusions below. Stablecoin bases in `config.yaml` are removed. A leveraged token is removed only when its base ends in UP, DOWN, BULL, or BEAR and the remaining prefix is itself a base that has a USDT spot pair. That drops BTCUP and keeps JUP and SYRUP.

Tokenized equities are removed with exchange metadata, not a ticker-suffix rule. Binance marks those stock and ETF tokens (NVDAB, TSLAB, and the rest of that product) with permission group `TRD_GRP_261` in `permissionSets`. The screener drops any symbol that carries a group listed in `tokenized_equity_permissions`. A coin is not removed only because its ticker ends in B, so BNB, ARB, and SHIB stay. The top 100 is filled from the remaining USDT crypto pairs by 24h quote volume.

All times are UTC. Bar time is the bar open time. A bar is closed when its close time is earlier than or equal to the scan time `T`. The forming bar is never used. For example, at 10:15 UTC the 10:00–11:00 1h bar is still forming, so the scan uses the 09:00–10:00 bar. A 1D bar is used only after 00:00 UTC of the next day.

Indicators are computed on closed bars only, walking forward one bar at a time. There is no negative shift and no centred window.

- EMA uses `alpha = 2 / (n + 1)`, an SMA seed at the first full window, then the usual recursive update. EMA200 is applied to 1D and 4h closes. EMA50 is applied to 1h and 15m closes.
- The higher-timeframe slope is EMA200 now minus EMA200 five bars earlier. Bull means the close is above EMA200 and that slope is positive. Bear means the close is below EMA200 and the slope is negative. Anything else is neutral. 1D and 4h are scored separately.
- An EMA50 pullback long means the latest closed bar's low touched the EMA50 and the close finished back above it. A pullback short means the high touched the EMA50 and the close finished back below it.
- RSI14 is Wilder's RSI: an SMA seed over the first 14 changes, then `(previous * 13 + current) / 14`. If average loss is 0, RSI is 100. If both averages are 0, RSI is 50. The long and short bands are the same, 40 to 60 inclusive. The band marks a pullback that is neither stretched nor exhausted.
- A volume spike means the bar's base-asset volume is at least 1.5 times the median of the previous 20 closed bars, not including the current bar. The same test is used for long and short.
- A symbol with fewer than 250 closed bars on any of the four timeframes is listed as `insufficient_history`, with the score left blank, and it is never alerted.

## Scoring and grades

Each side is scored on its own. The weights are fixed. They were not fitted.

| Condition | Timeframe | Long points | Short points |
| --- | --- | --- | --- |
| Price above a rising EMA200, or below a falling EMA200 | 1D | 20 if bull | 20 if bear |
| Price above a rising EMA200, or below a falling EMA200 | 4h | 20 if bull | 20 if bear |
| EMA50 pullback | 1h | 15 | 15 |
| EMA50 pullback | 15m | 10 | 10 |
| RSI14 inside 40–60 | 1h | 10 | 10 |
| RSI14 inside 40–60 | 15m | 5 | 5 |
| Volume at least 1.5 × the previous 20-bar median | 1h | 10 | 10 |
| Volume at least 1.5 × the previous 20-bar median | 15m | 10 | 10 |
| Total |  | 100 | 100 |

Grades, per side:

- **A**: score at least 75 and both the 1D and 4h trends agree with that side.
- **B**: score at least 55, and the row is not already A.
- **C**: score at least 35, and the row is not already A or B.
- Below 35: no grade. The row stays in the table and is not alerted.

The side in the table is the higher score. If the scores are equal, the side is long when both higher timeframes are bullish, short when both are bearish, and otherwise none. Both scores stay as columns. A symbol produces at most one alert per scan, on the side shown.

Grades A, B, and C stay on the table either way. The alert rule is separate: `alert_rule.min_grade` is A and `alert_rule.require_pullback` is true, so an alert is written only when the shown side is grade A and the EMA50 pullback scored on 1h or 15m (or both). A grade A row with no pullback is shown and not alerted. A grade B row is shown and not alerted, even when a pullback scored.

Rank is grade A, then B, then C, then blank. Inside a grade the higher score comes first, then higher 24h quote volume, then symbol A to Z. Rank runs from 1 to N.

## Alerts and dedupe

Each new alert is plain text:

```text
[Screener] PEPEUSDT SHORT grade A score 90
Scan 2026-12-10 16:30 UTC | 15m bar closed 16:30 UTC
1D trend: bear | 4h trend: bear
1h EMA50 pullback: yes | 15m EMA50 pullback: yes
1h RSI14: 45.0 (band) | 15m RSI14: 42.1 (band)
1h volume: 3.0x median | 15m volume: 0.7x median
Alert-only coding sample. Not trading advice.
```

That block is a real message from the committed snapshot, not a filled-in sample. Dry-run is the default. The text is appended to `outputs/alerts.log` (messages separated by a blank line) and one JSON object per alert is appended to `outputs/alerts.jsonl` with `scan_time`, `symbol`, `side`, `grade`, `score`, `bar_open_time_15m`, `setup_key`, `conditions`, and `sent`.

A real send is a `POST` to `https://api.telegram.org/bot<token>/sendMessage`. It runs only when both environment variables are set and the command includes `--send`. A failed send sets `sent` to false, stores the error text with the token removed, and the scan continues.

The dedupe key is `symbol | side | bar_open_time_15m` of the latest closed 15m bar. Keys already stored in `outputs/alert_state.json` are not alerted again. The CLI prints `duplicate skipped: ...` and the same line is appended to `alerts.log`. The grade is not part of the key, so a move from B to A on the same 15m bar is still a duplicate. Opening the dashboard does not append to `alerts.log` or rewrite `alert_state.json`. The caption counts how many of the current alert rows are already in that state file: `0 new, N already alerted` after a second scan of the same bar.

The committed `outputs/scan_summary.json` is the second scan of this snapshot bar. `alerts_new` is 0 and `alerts_duplicate` is 14. The first scan wrote the 14 messages that remain at the top of `alerts.log`.

## How to customize rules

Edit `config.yaml`, then run `pytest -q`.

- Universe: `universe_size` (1 to 300), `stablecoin_bases`, and `leveraged_suffixes`.
- Indicator lengths: `ema_htf_len`, `ema_pullback_len`, `slope_lookback`, `rsi_len`, `volume_median_len`, and `min_bars`. History lengths are `bars_15m`, `bars_1h`, `bars_4h`, and `bars_1d` (each at most 1000, because each series is one kline request).
- RSI band: `rsi_band_low` and `rsi_band_high`, with `0 < low < high < 100`. The same band is used for both sides.
- Volume: `volume_mult` must be greater than 0.
- Weights: `htf_1d`, `htf_4h`, `pullback_1h`, `pullback_15m`, `rsi_1h`, `rsi_15m`, `volume_1h`, `volume_15m`. They must sum to 100.
- Grades: `grade_a_min > grade_b_min > grade_c_min`. These thresholds only change the letter on the table.
- Alerts: `alert_rule.min_grade` is A, B, or C, and `alert_rule.require_pullback` is true or false. The committed rule is grade A plus an EMA50 pullback on 1h or 15m.
- Tokenized equities: `tokenized_equity_permissions` lists the exchangeInfo permission groups to drop. `TRD_GRP_261` is the Binance group on the stock tokens. Do not replace this with an "ends with B" rule.

To add a condition, compute it in `screener/conditions.py` from closed bars only, then give it points inside `score_symbol` in `screener/scoring.py` and add the weight to `config.yaml` so the weights still sum to 100. Run `pytest -q` after the change. An invalid config stops with an error and writes no output.

## Data snapshot

`data/snapshot/` is the default source for scans, tests, the dashboard, and the screenshots.

Downloaded 2026-12-10T16:42:18.360238+00:00. `https://api.binance.com` returned HTTP 451 from this network, so the files were read from `https://data-api.binance.vision`. 100 USDT crypto pairs after dropping tokenized equities (`TRD_GRP_261`). Forming bars (close time after the download time) were not stored. Details and the exclusion lists are in `data/snapshot/SOURCE.md`.

| File | What it holds |
| --- | --- |
| `universe.csv` | `symbol`, `base_asset`, `quote_volume_24h`, `rank` |
| `klines_15m.parquet` | 49,900 rows, 100 symbols, first open 2026-12-05 11:45 UTC, last close 2026-12-10 16:29:59.999 UTC |
| `klines_1h.parquet` | 49,599 rows, 100 symbols, first open 2026-11-19 21:00 UTC, last close 2026-12-10 15:59:59.999 UTC |
| `klines_4h.parquet` | 39,502 rows, 100 symbols, first open 2026-10-05 04:00 UTC, last close 2026-12-10 15:59:59.999 UTC |
| `klines_1d.parquet` | 36,860 rows, 100 symbols, first open 2025-11-06 00:00 UTC, last close 2026-12-09 23:59:59.999 UTC |

Columns in every kline file: `symbol`, `open_time`, `open`, `high`, `low`, `close`, `volume`, `close_time`, `quote_volume`. Times are UTC. The loader checks those columns, requires timezone-aware timestamps, sorts by symbol and open time, drops duplicate `(symbol, open_time)` rows (keeping the first), rejects `high < low`, and drops bars that are not closed at `T`. A missing snapshot stops with a message to run `python -m screener snapshot`.

On this snapshot the default scan scores 91 symbols. 9 are `insufficient_history` because they do not have 250 closed bars on every timeframe. The shown-side grades are 14 A, 43 B, and 29 C. The alert rule writes 14 alerts, all grade A with an EMA50 pullback.

## Tests

`pytest -q` runs offline on the committed snapshot. Telegram is never called: the send function is injected and replaced by a fake that records calls.

1. Hand-computed `EMA(..., 3)` with an SMA seed and Wilder `RSI(..., 3)`, matched to 1e-9.
2. Five snapshot symbols, latest closed bar of each timeframe. An independent plain-Python EMA, RSI, and 20-bar median (it does not call `screener.indicators`) matches the screener to 1e-6 relative. The 20 rows are `docs/hand_check_sample.csv`.
3. With `T` inside a forming bar on 15m, 1h, 4h, and 1D, that bar is not used, and the bar that is used closes at or before `T`.
4. A scan at `T1` on the full snapshot matches the same scan after every bar after `T1` is removed.
5. At a 15m close that is not a 1h, 4h, or 1D close, the 1h, 4h, and 1D bars in `bar_open_time_*` are the previous closed bars.
6. Synthetic bull, bear, and neutral trends, long and short EMA50 pullbacks, RSI band edges (40 and 60 included, 39.99 and 60.01 excluded), and a volume spike at exactly 1.5× the previous 20 bars.
7. All long conditions score 100, grade A. The two higher-timeframe trends alone score 40, grade C. Grade A requires both higher timeframes. Boundaries are checked at 75, 55, and 35.
8. Two snapshot scans at the same `T` write the same `scan_results.csv`. Shuffling the input order does not change the rank.
9. A fake `exchangeInfo` and `ticker/24hr` payload drops USDC, FDUSD, BTCUP, ETHDOWN, and a non-TRADING symbol, keeps JUP and SYRUP, and sorts the valid USDT pairs by quote volume. Tokenized equities that carry `TRD_GRP_261` (NVDAB, TSLAB) are dropped. BNB, ARB, and SHIB, which end in B and are not equities, stay.
10. A fake client whose `api.binance.com` call raises a connection error succeeds on `data-api.binance.vision`.
11. Two scans on the same 15m bar produce one alert. The next 15m bar can produce a new one. The same setup at a higher grade on the same bar is a duplicate.
12. Without the Telegram environment variables, no HTTP call is made and the alert is in `alerts.log` and `alerts.jsonl`. With both variables and `--send`, the injected sender is called once with that text. The token never appears in an output file.
13. Streamlit's `AppTest` loads `app.py` on the snapshot without an exception, the table has one row per universe symbol, and a grade filter reduces the rows. The page-load scan does not rewrite `outputs/alerts.log` or `outputs/alert_state.json`.

## Assumptions and limitations

The screener uses public Binance spot candles and closed bars only. The committed snapshot is a fixed point in time; live scans depend on Binance availability. Scores rank how many written conditions are met; they are not a forecast.

Spot candles only. There are no order books and no funding rates. Binance can be down or blocked by region; this environment received HTTP 451 from `api.binance.com` and used the public data host. The universe is the top 100 names by 24h quote volume at download time, so it inherits that snapshot's survivorship. The weights are the ones written above; they were not fitted. This project does not backtest alert outcomes.

## Disclaimer

This is a coding showcase of a Python multi-timeframe crypto screener with a Streamlit dashboard. It is alert-only: it places no orders and connects to no exchange account. It does not guarantee profit, win rate, or success in any funded-account evaluation, and it is not trading advice.

## License / reuse

The source is for Ugo Coppola's portfolio and for client conversations. It is not a licence to republish the project as a market product without his say-so.
