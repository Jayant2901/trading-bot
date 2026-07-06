"""
Input validation for CLI-supplied order parameters.

Kept deliberately independent of any network call so validation is instant
and testable without hitting the API. Basic format/business-rule checks only;
the exchange itself is the final source of truth (e.g. lot size, tick size),
and its rejection reasons are surfaced via BinanceAPIError.
"""

import re

VALID_SIDES = {"BUY", "SELL"}
VALID_ORDER_TYPES = {"MARKET", "LIMIT", "STOP", "STOP_MARKET"}
SYMBOL_PATTERN = re.compile(r"^[A-Z0-9]{5,20}$")


class ValidationError(ValueError):
    """Raised when user-supplied CLI input fails validation."""


def validate_symbol(symbol: str) -> str:
    if not symbol:
        raise ValidationError("Symbol is required (e.g. BTCUSDT).")
    symbol = symbol.strip().upper()
    if not SYMBOL_PATTERN.match(symbol):
        raise ValidationError(
            f"Invalid symbol '{symbol}'. Expected uppercase letters/digits, e.g. BTCUSDT."
        )
    return symbol


def validate_side(side: str) -> str:
    side = (side or "").strip().upper()
    if side not in VALID_SIDES:
        raise ValidationError(f"Side must be one of {sorted(VALID_SIDES)}, got '{side}'.")
    return side


def validate_order_type(order_type: str) -> str:
    order_type = (order_type or "").strip().upper()
    if order_type not in VALID_ORDER_TYPES:
        raise ValidationError(
            f"Order type must be one of {sorted(VALID_ORDER_TYPES)}, got '{order_type}'."
        )
    return order_type


def validate_quantity(quantity) -> float:
    try:
        qty = float(quantity)
    except (TypeError, ValueError):
        raise ValidationError(f"Quantity must be a number, got '{quantity}'.")
    if qty <= 0:
        raise ValidationError(f"Quantity must be positive, got {qty}.")
    return qty


def validate_price(price, required: bool, field_name: str = "price") -> float | None:
    if price is None:
        if required:
            raise ValidationError(f"{field_name} is required for this order type.")
        return None
    try:
        value = float(price)
    except (TypeError, ValueError):
        raise ValidationError(f"{field_name} must be a number, got '{price}'.")
    if value <= 0:
        raise ValidationError(f"{field_name} must be positive, got {value}.")
    return value


def validate_order_params(
    symbol: str,
    side: str,
    order_type: str,
    quantity,
    price=None,
    stop_price=None,
) -> dict:
    """
    Run all field-level validations plus cross-field rules
    (e.g. LIMIT requires price; STOP/STOP_MARKET require stop_price).
    Returns a normalized dict ready to hand to the order layer.
    """
    symbol = validate_symbol(symbol)
    side = validate_side(side)
    order_type = validate_order_type(order_type)
    quantity = validate_quantity(quantity)

    price_required = order_type in {"LIMIT", "STOP"}
    price = validate_price(price, required=price_required, field_name="price")

    stop_price_required = order_type in {"STOP", "STOP_MARKET"}
    stop_price = validate_price(stop_price, required=stop_price_required, field_name="stop_price")

    return {
        "symbol": symbol,
        "side": side,
        "order_type": order_type,
        "quantity": quantity,
        "price": price,
        "stop_price": stop_price,
    }
