#!/usr/bin/env python3
"""
CLI entry point for the Binance Futures Testnet trading bot.

Examples:
    python cli.py --symbol BTCUSDT --side BUY --type MARKET --quantity 0.01
    python cli.py --symbol BTCUSDT --side SELL --type LIMIT --quantity 0.01 --price 60000
    python cli.py --symbol BTCUSDT --side BUY --type STOP_MARKET --quantity 0.01 --stop-price 58000
    python cli.py --symbol BTCUSDT --side BUY --type MARKET --quantity 0.01 --dry-run

Credentials are read from --api-key/--api-secret, or the environment
variables BINANCE_TESTNET_API_KEY / BINANCE_TESTNET_API_SECRET if the
flags are omitted. Use --dry-run to exercise the whole app (validation,
logging, output formatting) without any credentials or network access.
"""

import argparse
import os
import sys

from bot.client import (
    BinanceFuturesClient, MockBinanceFuturesClient, DEFAULT_BASE_URL,
    format_number, BinanceAPIError, NetworkError,
)
from bot.logging_config import setup_logger
from bot.orders import OrderService
from bot.validators import ValidationError, validate_order_params

try:
    # Optional: if python-dotenv is installed and a .env file exists,
    # load BINANCE_TESTNET_API_KEY / BINANCE_TESTNET_API_SECRET from it into
    # the environment. This is the recommended way to supply real credentials
    # - .env is gitignored, so keys never get committed to the repo.
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Testnet API credentials (fallback defaults). Precedence order is:
# 1. --api-key / --api-secret CLI flags
# 2. BINANCE_TESTNET_API_KEY / BINANCE_TESTNET_API_SECRET env vars (loaded from .env above)
# 3. These fallback constants (intentionally blank - see README "Provide your API
#    credentials". Put real values in .env, which is gitignored, NOT here, since
#    this file is tracked by git and would leak credentials if filled in.)
DEFAULT_API_KEY = ""
DEFAULT_API_SECRET = ""

logger = setup_logger("trading_bot.cli")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="trading-bot",
        description="Place MARKET / LIMIT / STOP orders on Binance Futures Testnet (USDT-M).",
    )
    parser.add_argument("--symbol", default=None, help="Trading pair, e.g. BTCUSDT (required unless --check-auth)")
    parser.add_argument("--side", default=None, choices=["BUY", "SELL", "buy", "sell"])
    parser.add_argument(
        "--type", dest="order_type", default=None,
        choices=["MARKET", "LIMIT", "STOP", "STOP_MARKET", "market", "limit", "stop", "stop_market"],
        help="Order type. STOP and STOP_MARKET are bonus types (stop-limit / stop-market).",
    )
    parser.add_argument("--quantity", default=None, help="Order quantity, e.g. 0.01")
    parser.add_argument("--price", default=None, help="Required for LIMIT and STOP orders")
    parser.add_argument(
        "--stop-price", dest="stop_price", default=None,
        help="Required for STOP and STOP_MARKET orders (trigger price)",
    )
    parser.add_argument(
        "--api-key",
        default=os.environ.get("BINANCE_TESTNET_API_KEY", DEFAULT_API_KEY),
    )
    parser.add_argument(
        "--api-secret",
        default=os.environ.get("BINANCE_TESTNET_API_SECRET", DEFAULT_API_SECRET),
    )
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Simulate the order locally without calling Binance (no credentials/network needed).",
    )
    parser.add_argument(
        "--check-auth", action="store_true",
        help="Verify API key/secret against a read-only endpoint, then exit (no order is placed).",
    )
    return parser


def print_summary(title: str, lines: list[str]) -> None:
    print(f"\n{title}")
    print("-" * len(title))
    for line in lines:
        print(line)
    print()


def build_client(args):
    """Shared client construction for both --check-auth and normal order flow."""
    if args.dry_run:
        return MockBinanceFuturesClient()
    if not args.api_key or not args.api_secret:
        raise ValueError(
            "API key/secret not provided. Pass --api-key/--api-secret, set "
            "BINANCE_TESTNET_API_KEY / BINANCE_TESTNET_API_SECRET, or use --dry-run."
        )
    return BinanceFuturesClient(api_key=args.api_key, api_secret=args.api_secret, base_url=args.base_url)


def run_check_auth(args) -> int:
    """
    Hit a read-only, signed endpoint to confirm the API key/secret pair is
    valid and reachable - independent of whether trading permission is
    enabled. Useful for isolating "-2015 Invalid API-key..." errors: if this
    passes but order placement still fails with -2015, the key itself is
    fine and the problem is specifically missing trading permission.
    """
    try:
        client = build_client(args)
    except ValueError as exc:
        print(f"\n{exc}\n", file=sys.stderr)
        return 2

    print(f"\nChecking credentials against {args.base_url} ...")
    try:
        info = client.get_account_info()
    except BinanceAPIError as exc:
        logger.error("Auth check failed: %s", exc)
        print(f"FAILED: {exc}\n")
        if exc.code == -2015:
            print(
                "This means the key/secret pair itself is not valid for this endpoint. "
                "Double-check: (1) the key was generated at https://testnet.binancefuture.com "
                "specifically, (2) 'Enable Reading' is checked on it, (3) there's no IP "
                "restriction that excludes your current IP.\n"
            )
        return 1
    except NetworkError as exc:
        logger.error("Auth check failed: %s", exc)
        print(f"FAILED (network): {exc}\n")
        return 1

    can_trade = info.get("canTrade")
    logger.info("Auth check succeeded: canTrade=%s", can_trade)
    print("SUCCESS: credentials are valid and reachable.")
    print(f"canTrade: {can_trade}")
    if can_trade is False:
        print(
            "\nNote: canTrade is False - reading works, but trading permission is "
            "NOT enabled on this key. This is exactly what causes -2015 on order "
            "placement. Re-generate the key on testnet.binancefuture.com with trading enabled.\n"
        )
    else:
        print()
    return 0


def main(argv=None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.check_auth:
        return run_check_auth(args)

    # --- Manually enforce required fields (can't use argparse required=True
    # here because --check-auth is allowed to skip all of them) -----------
    missing = [
        name for name, value in [
            ("--symbol", args.symbol), ("--side", args.side),
            ("--type", args.order_type), ("--quantity", args.quantity),
        ] if value is None
    ]
    if missing:
        msg = f"Missing required argument(s): {', '.join(missing)}"
        logger.error(msg)
        print(f"\n{msg}\n", file=sys.stderr)
        return 2

    # --- Validate input ---------------------------------------------------
    try:
        params = validate_order_params(
            symbol=args.symbol,
            side=args.side,
            order_type=args.order_type,
            quantity=args.quantity,
            price=args.price,
            stop_price=args.stop_price,
        )
    except ValidationError as exc:
        logger.error("Input validation failed: %s", exc)
        print(f"\nInvalid input: {exc}\n", file=sys.stderr)
        return 2

    print_summary(
        "Order Request",
        [
            f"Symbol   : {params['symbol']}",
            f"Side     : {params['side']}",
            f"Type     : {params['order_type']}",
            f"Quantity : {format_number(params['quantity'])}",
            f"Price    : {format_number(params['price']) if params['price'] is not None else '-'}",
            f"Stop Px  : {format_number(params['stop_price']) if params['stop_price'] is not None else '-'}",
            f"Mode     : {'DRY RUN (simulated, no network call)' if args.dry_run else 'LIVE (testnet)'}",
        ],
    )

    # --- Build client -------------------------------------------------------
    try:
        client = build_client(args)
    except ValueError as exc:
        logger.error(str(exc))
        print(f"\n{exc}\n", file=sys.stderr)
        return 2

    # --- Place order ----------------------------------------------------
    service = OrderService(client)
    result = service.place_order(
        symbol=params["symbol"],
        side=params["side"],
        order_type=params["order_type"],
        quantity=params["quantity"],
        price=params["price"],
        stop_price=params["stop_price"],
    )

    print_summary("Order Response", result.as_summary_lines())

    if result.success:
        print(f"SUCCESS: order {result.order_id} placed with status {result.status}.\n")
        return 0
    else:
        print(f"FAILURE: {result.error_message}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
