#!/usr/bin/env python3
"""
Simple local web UI for the trading bot.

Reuses the exact same backend as cli.py (bot/client.py, bot/orders.py,
bot/validators.py) - this file only adds a browser-based form on top.
Runs entirely on your machine; your API credentials stay server-side
and are never sent to or exposed in the browser.

Run with:
    python webapp.py
Then open http://127.0.0.1:5000 in a browser.
"""

import os

from flask import Flask, render_template, request

from bot.client import (
    BinanceFuturesClient, MockBinanceFuturesClient, DEFAULT_BASE_URL,
    BinanceAPIError, NetworkError, format_number,
)
from bot.logging_config import setup_logger
from bot.orders import OrderService
from bot.validators import ValidationError, validate_order_params

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

app = Flask(__name__)
logger = setup_logger("trading_bot.webapp")

ORDER_TYPES = ["MARKET", "LIMIT", "STOP", "STOP_MARKET"]
SIDES = ["BUY", "SELL"]


def _get_client(api_key: str, api_secret: str, dry_run: bool):
    if dry_run:
        return MockBinanceFuturesClient()
    if not api_key or not api_secret:
        raise ValueError(
            "No API key/secret configured. Set BINANCE_TESTNET_API_KEY / "
            "BINANCE_TESTNET_API_SECRET in your .env file, or check 'Dry run'."
        )
    return BinanceFuturesClient(api_key=api_key, api_secret=api_secret, base_url=DEFAULT_BASE_URL)


def _env_credentials():
    return (
        os.environ.get("BINANCE_TESTNET_API_KEY", ""),
        os.environ.get("BINANCE_TESTNET_API_SECRET", ""),
    )


@app.route("/", methods=["GET"])
def index():
    api_key, api_secret = _env_credentials()
    return render_template(
        "index.html",
        order_types=ORDER_TYPES,
        sides=SIDES,
        creds_configured=bool(api_key and api_secret),
        base_url=DEFAULT_BASE_URL,
        form=None,
        request_summary=None,
        response_summary=None,
        error=None,
        success=None,
    )


@app.route("/place-order", methods=["POST"])
def place_order():
    api_key, api_secret = _env_credentials()
    form = request.form
    dry_run = form.get("dry_run") == "on"

    # Keep whatever the user typed so the form re-populates on error.
    sticky_form = {
        "symbol": form.get("symbol", ""),
        "side": form.get("side", "BUY"),
        "order_type": form.get("order_type", "MARKET"),
        "quantity": form.get("quantity", ""),
        "price": form.get("price", ""),
        "stop_price": form.get("stop_price", ""),
        "dry_run": dry_run,
    }
    base_ctx = dict(
        order_types=ORDER_TYPES, sides=SIDES,
        creds_configured=bool(api_key and api_secret),
        base_url=DEFAULT_BASE_URL, form=sticky_form,
        request_summary=None, response_summary=None, error=None, success=None,
    )

    # --- Validate input ---------------------------------------------------
    try:
        params = validate_order_params(
            symbol=form.get("symbol", ""),
            side=form.get("side", ""),
            order_type=form.get("order_type", ""),
            quantity=form.get("quantity", ""),
            price=form.get("price") or None,
            stop_price=form.get("stop_price") or None,
        )
    except ValidationError as exc:
        logger.error("Web UI input validation failed: %s", exc)
        base_ctx["error"] = str(exc)
        return render_template("index.html", **base_ctx)

    base_ctx["request_summary"] = {
        "symbol": params["symbol"],
        "side": params["side"],
        "order_type": params["order_type"],
        "quantity": format_number(params["quantity"]),
        "price": format_number(params["price"]) if params["price"] is not None else "-",
        "stop_price": format_number(params["stop_price"]) if params["stop_price"] is not None else "-",
        "mode": "DRY RUN (simulated)" if dry_run else "LIVE (testnet)",
    }

    # --- Build client and place order --------------------------------------
    try:
        client = _get_client(api_key, api_secret, dry_run)
    except ValueError as exc:
        base_ctx["error"] = str(exc)
        return render_template("index.html", **base_ctx)

    service = OrderService(client)
    result = service.place_order(
        symbol=params["symbol"],
        side=params["side"],
        order_type=params["order_type"],
        quantity=params["quantity"],
        price=params["price"],
        stop_price=params["stop_price"],
    )

    if result.success:
        base_ctx["success"] = True
        base_ctx["response_summary"] = {
            "order_id": result.order_id,
            "status": result.status,
            "symbol": result.symbol,
            "side": result.side,
            "order_type": result.order_type,
            "orig_qty": result.orig_qty,
            "executed_qty": result.executed_qty,
            "avg_price": result.avg_price,
            "price": result.price,
        }
    else:
        base_ctx["success"] = False
        base_ctx["error"] = result.error_message

    return render_template("index.html", **base_ctx)


@app.route("/check-auth", methods=["POST"])
def check_auth():
    api_key, api_secret = _env_credentials()
    dry_run = request.form.get("dry_run") == "on"
    base_ctx = dict(
        order_types=ORDER_TYPES, sides=SIDES,
        creds_configured=bool(api_key and api_secret),
        base_url=DEFAULT_BASE_URL, form=None,
        request_summary=None, response_summary=None, error=None, success=None,
    )

    try:
        client = _get_client(api_key, api_secret, dry_run)
        info = client.get_account_info()
    except ValueError as exc:
        base_ctx["error"] = str(exc)
        return render_template("index.html", **base_ctx)
    except BinanceAPIError as exc:
        base_ctx["error"] = f"Auth check failed: {exc}"
        return render_template("index.html", **base_ctx)
    except NetworkError as exc:
        base_ctx["error"] = f"Auth check failed (network): {exc}"
        return render_template("index.html", **base_ctx)

    can_trade = info.get("canTrade")
    logger.info("Auth check succeeded: canTrade=%s", can_trade)
    base_ctx["success"] = True
    base_ctx["auth_check_result"] = {
        "can_trade": can_trade,
        "warning": can_trade is False,
    }
    return render_template("index.html", **base_ctx)


if __name__ == "__main__":
    print("\nStarting trading bot web UI at http://127.0.0.1:5000\n")
    app.run(host="127.0.0.1", port=5000, debug=False)
