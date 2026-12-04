"""Exact minor-unit helpers. Floats are rejected."""

from __future__ import annotations

SCALES: dict[str, int] = {"LKR": 2, "USD": 2}
SURPLUS_MINIMUM_MINOR: dict[str, int] = {"LKR": 100_000, "USD": 1_000}


class MoneyError(ValueError):
    """Raised when a money input is not an exact integer amount."""


def _require_int(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise MoneyError(f"{label} must be an int")
    return value


def scale(currency: str) -> int:
    try:
        return SCALES[currency]
    except KeyError as exc:
        raise MoneyError(f"unsupported currency: {currency}") from exc


def surplus_minimum_minor(currency: str) -> int:
    try:
        return SURPLUS_MINIMUM_MINOR[currency]
    except KeyError as exc:
        raise MoneyError(f"unsupported currency: {currency}") from exc


def trunc_div(numerator: int, denominator: int) -> int:
    """Divide and truncate toward zero. The denominator must be positive."""
    numerator = _require_int(numerator, "numerator")
    denominator = _require_int(denominator, "denominator")
    if denominator == 0:
        raise MoneyError("division by zero")
    if denominator < 0:
        raise MoneyError("denominator must be positive")
    sign = -1 if numerator < 0 else 1
    return sign * (abs(numerator) // denominator)


def savings_rate_bps(balance_minor: int, income_minor: int) -> int:
    """Return the savings rate in basis points, truncated toward zero."""
    balance_minor = _require_int(balance_minor, "balance")
    income_minor = _require_int(income_minor, "income")
    if income_minor <= 0:
        return 0
    return trunc_div(balance_minor * 10_000, income_minor)


def decimal_amount(amount_minor: int, currency: str) -> str:
    """Format minor units as a decimal string. A negative amount keeps the minus."""
    amount_minor = _require_int(amount_minor, "amount")
    digits = scale(currency)
    sign = "-" if amount_minor < 0 else ""
    whole, fraction = divmod(abs(amount_minor), 10**digits)
    return f"{sign}{whole}.{fraction:0{digits}d}"


def format_amount(amount_minor: int, currency: str) -> str:
    """Format minor units as 'LKR 1,000.00'. A negative amount keeps the minus first."""
    amount_minor = _require_int(amount_minor, "amount")
    digits = scale(currency)
    sign = "-" if amount_minor < 0 else ""
    whole, fraction = divmod(abs(amount_minor), 10**digits)
    return f"{sign}{currency} {whole:,}.{fraction:0{digits}d}"
