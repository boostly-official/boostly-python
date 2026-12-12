"""Exact money arithmetic for Boostly amounts.

Boostly counts money in integer **minor units: 1 unit = 1/10000 USD** (``"price_unit": "1/10000 USD"``).
These helpers convert without floating-point errors. A ``float`` is refused on purpose: ``0.1 + 0.2`` is not
``0.3`` in binary floating point, and money must never depend on that.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Union

__all__ = ["MINOR_PER_USD", "MAX_AMOUNT_MINOR", "minor_to_usd", "usd_to_minor", "format_usd", "check_amount"]

MINOR_PER_USD = 10_000
MAX_AMOUNT_MINOR = 10**12  # the largest amount the API accepts in one request


def check_amount(amount_minor: object, name: str = "amount_minor") -> int:
    """Validate a positive amount in minor units, as the API requires (1 … 10**12). Returns it unchanged."""
    if isinstance(amount_minor, bool) or not isinstance(amount_minor, int):
        raise TypeError(f"{name} must be an int number of minor units (1/10000 USD), got {type(amount_minor).__name__}")
    if not 0 < amount_minor <= MAX_AMOUNT_MINOR:
        raise ValueError(f"{name} must be between 1 and {MAX_AMOUNT_MINOR}")
    return amount_minor


def minor_to_usd(amount_minor: int) -> Decimal:
    """``12345`` → ``Decimal('1.2345')``."""
    if isinstance(amount_minor, bool) or not isinstance(amount_minor, int):
        raise TypeError("amount_minor must be an int")
    return Decimal(amount_minor).scaleb(-4)


def usd_to_minor(usd: Union[Decimal, str, int]) -> int:
    """``"1.2345"`` → ``12345``. Raises ``ValueError`` if the amount has more than 4 decimal places."""
    if isinstance(usd, (bool, float)) or not isinstance(usd, (Decimal, str, int)):
        raise TypeError("usd must be a Decimal, str or int, never float")
    try:
        value = Decimal(usd.strip() if isinstance(usd, str) else usd)
    except InvalidOperation:
        raise ValueError(f"not a number: {usd!r}") from None
    if not value.is_finite():
        raise ValueError("amount must be finite")
    minor = value * MINOR_PER_USD
    if minor != minor.to_integral_value():
        raise ValueError("Boostly amounts have at most 4 decimal places (1/10000 USD)")
    return int(minor)


def format_usd(amount_minor: int) -> str:
    """``12345`` → ``"$1.2345"``; ``-500`` → ``"-$0.05"``. Trailing zeros after two decimals are dropped."""
    value = minor_to_usd(amount_minor)
    sign = "-" if value < 0 else ""
    text = f"{abs(value):.4f}".rstrip("0")
    whole, _, cents = text.partition(".")
    return f"{sign}${whole}.{cents.ljust(2, '0')}"
