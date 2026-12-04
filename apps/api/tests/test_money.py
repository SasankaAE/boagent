import pytest

from app.money import (
    MoneyError,
    format_amount,
    savings_rate_bps,
    scale,
    surplus_minimum_minor,
    trunc_div,
)


def test_scales_and_surplus_minimums() -> None:
    assert scale("LKR") == 2
    assert scale("USD") == 2
    assert surplus_minimum_minor("LKR") == 100_000
    assert surplus_minimum_minor("USD") == 1_000


def test_unsupported_currency() -> None:
    with pytest.raises(MoneyError):
        scale("EUR")
    with pytest.raises(MoneyError):
        surplus_minimum_minor("EUR")


def test_savings_rate_truncates_toward_zero() -> None:
    assert savings_rate_bps(balance_minor=-1, income_minor=0) == 0
    assert savings_rate_bps(balance_minor=100, income_minor=0) == 0
    assert savings_rate_bps(balance_minor=100, income_minor=300) == 3333
    assert savings_rate_bps(balance_minor=-1, income_minor=3) == -3333
    assert savings_rate_bps(balance_minor=-10_000, income_minor=10_000) == -10_000


def test_trunc_div_rejects_floats_and_negative_denominators() -> None:
    with pytest.raises(MoneyError):
        trunc_div(1.5, 1)  # type: ignore[arg-type]
    with pytest.raises(MoneyError):
        savings_rate_bps(True, 1)  # type: ignore[arg-type]
    with pytest.raises(MoneyError):
        trunc_div(1, -1)


def test_format_amount() -> None:
    assert format_amount(100_000, "LKR") == "LKR 1,000.00"
    assert format_amount(1_000, "USD") == "USD 10.00"
    assert format_amount(-150, "USD") == "-USD 1.50"
