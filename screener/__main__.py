"""CLI: python -m screener snapshot | python -m screener scan."""

from __future__ import annotations

import argparse
import sys

from screener.binance import BinanceError
from screener.config import ConfigError, load_config
from screener.data import DataError
from screener.scan import run_scan
from screener.snapshot import fetch_market, write_snapshot


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m screener",
        description="Multi-timeframe crypto screener. Alert-only: it places no orders.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("snapshot", help="Download public Binance candles into data/snapshot")
    scan = sub.add_parser("scan", help="Scan the universe and write outputs")
    scan.add_argument(
        "--source",
        choices=["snapshot", "live"],
        default=None,
        help="Data source. Default: the source in config.yaml (snapshot).",
    )
    scan.add_argument("--as-of", dest="as_of", default=None, help="Scan time T as an ISO UTC timestamp")
    scan.add_argument(
        "--send",
        action="store_true",
        help="Post Telegram messages when TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are set",
    )
    scan.add_argument(
        "--reset-alerts",
        action="store_true",
        help="Clear outputs/alert_state.json before this scan so setups can alert again",
    )
    return parser


def main(argv: list[str] | None = None, config_path: str | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        config = load_config(config_path)
        if args.command == "snapshot":
            universe, klines, meta = fetch_market(config)
            write_snapshot(universe, klines, meta, config.snapshot_dir, config)
            return 0
        if args.command == "scan":
            run_scan(
                config,
                source=args.source,
                as_of=args.as_of,
                send=args.send,
                reset_alerts=args.reset_alerts,
            )
            return 0
    except (ConfigError, DataError, BinanceError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"error: unknown command {args.command}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
