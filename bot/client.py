"""
Thin REST client for Binance Futures Testnet (USDT-M).

This module owns ALL network I/O and request signing. Nothing above this layer
(orders.py, cli.py) should know about HTTP, HMAC signatures, or Binance's
specific endpoint paths - that separation is what makes orders.py/cli.py
testable and keeps API-specific concerns in one place.

Docs: https://binance-docs.github.io/apidocs/futures/en/
Testnet base URL: https://testnet.binancefuture.com
"""

import hashlib
import hmac
import time
from urllib.parse import urlencode

import requests

from bot.logging_config import setup_logger

logger = setup_logger("trading_bot.client")

DEFAULT_BASE_URL = "https://testnet.binancefuture.com"
RECV_WINDOW_MS = 5000
REQUEST_TIMEOUT_S = 10


def format_number(value) -> str:
    """
    Format a number for Binance's API (and for display) without scientific notation.

    Plain str(float) can render small numbers like 0.00001 as '1e-05',
    which Binance's API rejects. This keeps a fixed-point decimal string
    and trims trailing zeros (but never turns "5" into "5." with nothing after).
    """
    text = f"{float(value):.8f}".rstrip("0")
    return text[:-1] if text.endswith(".") else text


def _clean_params(params: dict) -> dict:
    """
    Drop any key whose value is None, and render numeric values as
    fixed-point strings. This is the single choke point that guarantees
    a None (e.g. an omitted price on a MARKET order) can never leak into
    a signed query string as the literal text "None".
    """
    cleaned = {}
    for key, value in params.items():
        if value is None:
            continue
        if isinstance(value, float):
            cleaned[key] = format_number(value)
        else:
            cleaned[key] = value
    return cleaned


class BinanceAPIError(Exception):
    """Raised when Binance returns an error response (4xx/5xx with a Binance error code)."""

    def __init__(self, status_code: int, code, message: str):
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(f"Binance API error {code} (HTTP {status_code}): {message}")


class NetworkError(Exception):
    """Raised for connection failures, timeouts, or DNS issues reaching Binance."""


class BinanceFuturesClient:
    """
    Minimal signed REST client for Binance USDT-M Futures (works against
    testnet or live by swapping base_url - testnet is the default here).
    """

    def __init__(self, api_key: str, api_secret: str, base_url: str = DEFAULT_BASE_URL):
        if not api_key or not api_secret:
            raise ValueError("api_key and api_secret are required.")
        self.api_key = api_key
        self.api_secret = api_secret
        self.base_url = base_url.rstrip("/")
        self._session = requests.Session()
        self._session.headers.update({"X-MBX-APIKEY": self.api_key})

    # -- internals -----------------------------------------------------------

    def _sign(self, params: dict) -> dict:
        # Clean BEFORE signing, so the query string that gets signed is
        # byte-for-byte identical to the one actually sent - no None values,
        # no scientific-notation floats sneaking in after the signature is computed.
        params = _clean_params(params)
        params["timestamp"] = int(time.time() * 1000)
        params["recvWindow"] = RECV_WINDOW_MS
        query_string = urlencode(params, doseq=True)
        signature = hmac.new(
            self.api_secret.encode("utf-8"), query_string.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        params["signature"] = signature
        return params

    def _request(self, method: str, endpoint: str, params: dict = None, signed: bool = True):
        url = f"{self.base_url}{endpoint}"
        params = params or {}
        if signed:
            params = self._sign(params)
        else:
            params = _clean_params(params)

        # Log the outgoing request. Mask the signature/key so secrets never land in the log file.
        safe_params = {k: v for k, v in params.items() if k != "signature"}
        logger.debug("REQUEST %s %s params=%s", method, url, safe_params)

        try:
            response = self._session.request(
                method, url, params=params if method == "GET" else None,
                data=params if method != "GET" else None,
                timeout=REQUEST_TIMEOUT_S,
            )
        except requests.exceptions.Timeout as exc:
            logger.error("Request timed out: %s %s", method, url)
            raise NetworkError(f"Request to {url} timed out after {REQUEST_TIMEOUT_S}s") from exc
        except requests.exceptions.ConnectionError as exc:
            logger.error("Connection error reaching %s: %s", url, exc)
            raise NetworkError(f"Could not connect to {url}: {exc}") from exc
        except requests.exceptions.RequestException as exc:
            logger.error("Unexpected network error calling %s: %s", url, exc)
            raise NetworkError(f"Network error calling {url}: {exc}") from exc

        logger.debug("RESPONSE %s %s status=%s body=%s", method, url, response.status_code, response.text)

        try:
            payload = response.json()
        except ValueError:
            payload = {"raw": response.text}

        if not response.ok:
            code = payload.get("code", response.status_code)
            message = payload.get("msg", "Unknown error")
            logger.error("Binance rejected request: code=%s msg=%s", code, message)
            raise BinanceAPIError(response.status_code, code, message)

        return payload

    # -- public endpoints ------------------------------------------------------

    def ping(self) -> dict:
        """Connectivity check. GET /fapi/v1/ping"""
        return self._request("GET", "/fapi/v1/ping", signed=False)

    def get_server_time(self) -> dict:
        """GET /fapi/v1/time"""
        return self._request("GET", "/fapi/v1/time", signed=False)

    def get_account_info(self) -> dict:
        """
        GET /fapi/v2/account - signed, read-only account snapshot.

        Only requires the "Enable Reading" permission, so this is the
        cheapest possible way to confirm an API key/secret pair is valid
        and reachable BEFORE trying to place an order (which additionally
        requires trading permission to be enabled on the key).
        """
        return self._request("GET", "/fapi/v2/account", signed=True)

    # -- trading endpoints -------------------------------------------------

    def place_order(
        self,
        symbol: str,
        side: str,
        order_type: str,
        quantity: float,
        price: float = None,
        stop_price: float = None,
        time_in_force: str = "GTC",
    ) -> dict:
        """
        POST /fapi/v1/order

        symbol, side, order_type are expected to already be validated/normalized
        by bot.validators before reaching this method.
        """
        params = {
            "symbol": symbol,
            "side": side,
            "type": order_type,
            "quantity": quantity,
        }

        if order_type == "LIMIT":
            params["price"] = price
            params["timeInForce"] = time_in_force
        elif order_type == "STOP":
            params["price"] = price
            params["stopPrice"] = stop_price
            params["timeInForce"] = time_in_force
        elif order_type == "STOP_MARKET":
            params["stopPrice"] = stop_price
        # MARKET needs nothing extra beyond symbol/side/type/quantity.

        logger.info(
            "Placing %s %s order: symbol=%s qty=%s price=%s stop_price=%s",
            order_type, side, symbol, format_number(quantity),
            format_number(price) if price is not None else "-",
            format_number(stop_price) if stop_price is not None else "-",
        )
        return self._request("POST", "/fapi/v1/order", params=params, signed=True)

    def get_order(self, symbol: str, order_id: int) -> dict:
        """GET /fapi/v1/order - fetch status of a previously placed order."""
        params = {"symbol": symbol, "orderId": order_id}
        return self._request("GET", "/fapi/v1/order", params=params, signed=True)

    def get_account_balance(self) -> dict:
        """
        GET /fapi/v2/balance - lightweight signed endpoint used purely as an
        auth diagnostic. Only requires "Enable Reading" permission, so it's
        the fastest way to confirm a key/secret pair is valid (and reaching
        the right environment) before attempting anything that needs trading
        permission, like place_order.
        """
        return self._request("GET", "/fapi/v2/balance", signed=True)


class MockBinanceFuturesClient:
    """
    Drop-in stand-in for BinanceFuturesClient that makes NO network calls.

    Used only when --dry-run is passed on the CLI (e.g. no testnet credentials
    on hand yet, or demonstrating the app's logging/output format offline).
    It mimics Binance's response *shape* so the rest of the app (orders.py,
    cli.py) exercises the exact same code path as it would against the real
    testnet. It is intentionally simple and does NOT re-implement exchange
    matching logic, margin checks, etc.
    """

    def __init__(self, *_, **__):
        self._next_order_id = 1000000

    def place_order(
        self,
        symbol: str,
        side: str,
        order_type: str,
        quantity: float,
        price: float = None,
        stop_price: float = None,
        time_in_force: str = "GTC",
    ) -> dict:
        self._next_order_id += 1
        logger.info(
            "[DRY RUN] Simulating %s %s order: symbol=%s qty=%s price=%s stop_price=%s",
            order_type, side, symbol, format_number(quantity),
            format_number(price) if price is not None else "-",
            format_number(stop_price) if stop_price is not None else "-",
        )
        # MARKET orders simulate an immediate full fill at a synthetic price;
        # LIMIT/STOP orders simulate resting on the book (NEW, unfilled).
        if order_type == "MARKET":
            fill_price = price if price is not None else 50000.0
            response = {
                "orderId": self._next_order_id,
                "symbol": symbol,
                "status": "FILLED",
                "side": side,
                "type": order_type,
                "origQty": format_number(quantity),
                "executedQty": format_number(quantity),
                "avgPrice": f"{fill_price:.2f}",
                "price": "0",
            }
        else:
            response = {
                "orderId": self._next_order_id,
                "symbol": symbol,
                "status": "NEW",
                "side": side,
                "type": order_type,
                "origQty": format_number(quantity),
                "executedQty": "0",
                "avgPrice": "0.00",
                "price": format_number(price) if price is not None else "0",
                "stopPrice": format_number(stop_price) if stop_price is not None else "0",
            }
        logger.debug("[DRY RUN] Simulated response: %s", response)
        return response

    def get_order(self, symbol: str, order_id: int) -> dict:
        return {"orderId": order_id, "symbol": symbol, "status": "NEW"}

    def get_account_info(self) -> dict:
        return {
            "canTrade": True,
            "totalWalletBalance": "15000.00000000",
            "availableBalance": "15000.00000000",
            "assets": [{"asset": "USDT", "walletBalance": "15000.00000000"}],
        }
