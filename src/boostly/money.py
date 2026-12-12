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
    # Built from digits, so the caller's decimal context (precision, rounding) cannot change the result.
    digits = tuple(int(d) for d in str(abs(amount_minor)))
    return Decimal((1 if amount_minor < 0 else 0, digits, -4))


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
    # Integer arithmetic on the exact digits: independent of the caller's decimal context (precision, rounding).
    sign, digits, power = value.as_tuple()
    exponent = int(power) + 4  # a finite Decimal has an int exponent; dollars → minor units
    number = int("".join(map(str, digits)) or "0")
    if number and len(str(number)) + exponent > 40:  # far above any amount (the API takes up to 10**12)
        raise ValueError("amount is too large")
    if exponent >= 0:
        minor = number * int(10**exponent)
    else:
        minor, rest = divmod(number, int(10 ** (-exponent)))
        if rest:
            raise ValueError("Boostly amounts have at most 4 decimal places (1/10000 USD)")
    return -minor if sign else minor


def format_usd(amount_minor: int) -> str:
    """``12345`` → ``"$1.2345"``; ``-500`` → ``"-$0.05"``. Trailing zeros after two decimals are dropped."""
    if isinstance(amount_minor, bool) or not isinstance(amount_minor, int):
        raise TypeError("amount_minor must be an int")
    # Integer arithmetic: the caller's decimal context cannot round the amount shown.
    whole, fraction = divmod(abs(amount_minor), MINOR_PER_USD)
    cents = f"{fraction:04d}".rstrip("0").ljust(2, "0")
    return f"{'-' if amount_minor < 0 else ''}${whole}.{cents}"
