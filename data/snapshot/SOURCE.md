# Snapshot source

- Download time (UTC): 2026-12-10T16:42:18.360238+00:00
- Binance server time (UTC): 2026-12-10T16:42:18.450000+00:00
- Hosts used: https://data-api.binance.vision
- Symbol count: 100
- Universe: top 100 USDT spot pairs by 24h quote volume (100 kept)

## Bar counts

| Timeframe | Rows | Symbols | First open (UTC) | Last close (UTC) |
| --- | ---: | ---: | --- | --- |
| 15m | 49900 | 100 | 2026-12-05T11:45:00+00:00 | 2026-12-10T16:29:59.999000+00:00 |
| 1h | 49599 | 100 | 2026-11-19T21:00:00+00:00 | 2026-12-10T15:59:59.999000+00:00 |
| 4h | 39502 | 100 | 2026-10-05T04:00:00+00:00 | 2026-12-10T15:59:59.999000+00:00 |
| 1D | 36860 | 100 | 2025-11-06T00:00:00+00:00 | 2026-12-09T23:59:59.999000+00:00 |

## Exclusions

- Stablecoin bases: USDC, FDUSD, TUSD, USDP, DAI, BUSD, USD1, PYUSD, RLUSD, BFUSD, EUR, AEUR, EURI, XUSD
- Leveraged suffixes: UP, DOWN, BULL, BEAR. A base is excluded only when it ends with one of these and the remaining prefix is itself a base asset with a USDT spot pair (BTCUP is excluded, JUP and SYRUP are kept).
- Non-TRADING symbols, non-USDT quotes, and symbols that are not spot-enabled are excluded.
- Tokenized equities: symbols whose exchangeInfo permissionSets include TRD_GRP_261. This is Binance's marker for stock and ETF tokens such as NVDAB and TSLAB. A base is not removed only because its ticker ends in B, so BNB, ARB, and SHIB stay.

## Endpoints

- GET /api/v3/exchangeInfo
- GET /api/v3/ticker/24hr
- GET /api/v3/klines (one request per symbol and timeframe, limit at most 1000)
- GET /api/v3/time (clock used to drop the still-forming bar)

No API key. Bars whose close time is after the download time were not stored.

## Host fallback

- https://api.binance.com/api/v3/exchangeInfo: HTTP 451

Display download time: 2026-12-10 16:42:18.360238 UTC
