"""Money as `Decimal`: parsing, formatting, and the Paperless monetary format.

Floats never touch an amount. A balance check that is off by one cent must fail, and binary floating
point cannot promise that.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

CENT = Decimal("0.01")

# Paperless stores a monetary custom field as "EUR123.45"; the currency code is optional ("123.45",
# then Paperless shows its default currency) and the amount may be negative.
_PAPERLESS_MONETARY = re.compile(r"^\s*([A-Z]{3})?\s*(-?\d+(?:\.\d+)?)\s*$")


class MoneyError(ValueError):
    """A text that should be an amount is not one."""


def parse_decimal(text: str | int | Decimal) -> Decimal:
    """A plain decimal number ("1234.5", "-0.10") as `Decimal`; no thousands separators, dot as decimal point."""
    if isinstance(text, Decimal):
        return text
    if isinstance(text, bool) or not isinstance(text, (str, int)):
        raise MoneyError(f"not an amount: {text!r}")
    try:
        value = Decimal(str(text).strip())
    except InvalidOperation as exc:
        raise MoneyError(f"not an amount: {text!r}") from exc
    if not value.is_finite():
        raise MoneyError(f"not an amount: {text!r}")
    return value


def parse_paperless_monetary(value: object, default_currency: str = "") -> tuple[str, Decimal] | None:
    """(currency, amount) of a Paperless monetary field value, or None for an empty field.

    A value that is set but unreadable raises `MoneyError`: a silently skipped amount would hide an
    invoice from the matching."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        # Older Paperless versions stored monetary fields as numbers; str() keeps what the API sent.
        return default_currency, parse_decimal(str(value))
    if not isinstance(value, str):
        raise MoneyError(f"not a monetary value: {value!r}")
    match = _PAPERLESS_MONETARY.match(value)
    if not match:
        raise MoneyError(f"not a monetary value: {value!r}")
    return match.group(1) or default_currency, parse_decimal(match.group(2))


def format_amount(amount: Decimal) -> str:
    """Two decimals, dot, minus sign: the form used in storage and exports."""
    return f"{amount.quantize(CENT):f}"
