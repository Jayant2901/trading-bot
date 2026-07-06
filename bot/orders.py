"""
Order placement logic: sits between the CLI and the Binance client.

Responsible for:
- Turning validated CLI input into a client.place_order() call
- Logging the request summary and response summary at INFO level
  (the client itself logs raw wire-level detail at DEBUG level)
- Normalizing the response into a small OrderResult the CLI can print
"""

from dataclasses import dataclass

from bot.client import BinanceAPIError, NetworkError, format_number
from bot.logging_config import setup_logger

logger = setup_logger("trading_bot.orders")


def _fmt(value) -> str:
    """Display helper: '-' for missing values, fixed-point (no sci-notation) for numbers."""
    return format_number(value) if value is not None else "-"


@dataclass
class OrderResult:
    success: bool
    order_id: int = None
    status: str = None
    symbol: str = None
    side: str = None
    order_type: str = None
    orig_qty: str = None
    executed_qty: str = None
    avg_price: str = None
    price: str = None
    error_message: str = None

    def as_summary_lines(self) -> list[str]:
        if not self.success:
            return [f"Order FAILED: {self.error_message}"]
        lines = [
            f"Order ID       : {self.order_id}",
            f"Status         : {self.status}",
            f"Symbol         : {self.symbol}",
            f"Side           : {self.side}",
            f"Type           : {self.order_type}",
            f"Quantity       : {self.orig_qty}",
            f"Executed Qty   : {self.executed_qty}",
        ]
        if self.avg_price and self.avg_price not in ("0", "0.00", "0.00000000"):
            lines.append(f"Avg Fill Price : {self.avg_price}")
        if self.price and self.price not in ("0", "0.00000000"):
            lines.append(f"Order Price    : {self.price}")
        return lines


class OrderService:
    """High-level façade used by the CLI. Wraps a BinanceFuturesClient
    (real or mock) and handles logging + error translation."""

    def __init__(self, client):
        self.client = client

    def place_order(
        self,
        symbol: str,
        side: str,
        order_type: str,
        quantity: float,
        price: float = None,
        stop_price: float = None,
    ) -> OrderResult:
        logger.info(
            "Order request: %s %s %s qty=%s price=%s stop_price=%s",
            symbol, side, order_type, format_number(quantity), _fmt(price), _fmt(stop_price),
        )
        try:
            response = self.client.place_order(
                symbol=symbol,
                side=side,
                order_type=order_type,
                quantity=quantity,
                price=price,
                stop_price=stop_price,
            )
        except BinanceAPIError as exc:
            logger.error("Order rejected by Binance: %s", exc)
            return OrderResult(success=False, error_message=str(exc))
        except NetworkError as exc:
            logger.error("Order failed due to network error: %s", exc)
            return OrderResult(success=False, error_message=str(exc))

        result = OrderResult(
            success=True,
            order_id=response.get("orderId"),
            status=response.get("status"),
            symbol=response.get("symbol"),
            side=response.get("side"),
            order_type=response.get("type"),
            orig_qty=response.get("origQty"),
            executed_qty=response.get("executedQty"),
            avg_price=response.get("avgPrice"),
            price=response.get("price"),
        )
        logger.info(
            "Order accepted: orderId=%s status=%s executedQty=%s",
            result.order_id, result.status, result.executed_qty,
        )
        return result
