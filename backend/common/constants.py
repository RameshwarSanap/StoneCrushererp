"""Shared domain constants for precision, rounding, and units."""
from decimal import ROUND_HALF_UP, Decimal

# Standard NUMERIC precision aligned with docs/03-database-design.md
MONEY_MAX_DIGITS = 14
MONEY_DECIMAL_PLACES = 2
RATE_MAX_DIGITS = 14
RATE_DECIMAL_PLACES = 4
QTY_MAX_DIGITS = 14
QTY_DECIMAL_PLACES = 3

MONEY_QUANT = Decimal("0.01")
RATE_QUANT = Decimal("0.0001")
QTY_QUANT = Decimal("0.001")


def round_money(value: Decimal) -> Decimal:
    return value.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def round_rate(value: Decimal) -> Decimal:
    return value.quantize(RATE_QUANT, rounding=ROUND_HALF_UP)


def round_qty(value: Decimal) -> Decimal:
    return value.quantize(QTY_QUANT, rounding=ROUND_HALF_UP)
