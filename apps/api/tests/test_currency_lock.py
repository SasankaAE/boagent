import pytest

from app.errors import ApiError
from app.profile import currency_is_locked, require_timezone


def test_currency_lock_predicate() -> None:
    assert currency_is_locked(transactions=0, budgets=0, goals=0) is False
    assert currency_is_locked(transactions=1, budgets=0, goals=0) is True
    assert currency_is_locked(transactions=0, budgets=1, goals=0) is True
    assert currency_is_locked(transactions=0, budgets=0, goals=1) is True


def test_timezone_accepts_colombo_and_rejects_unknown_names() -> None:
    assert require_timezone("Asia/Colombo") == "Asia/Colombo"
    assert require_timezone("America/New_York") == "America/New_York"
    with pytest.raises(ApiError) as caught:
        require_timezone("Not/AZone")
    assert caught.value.status_code == 422
    assert caught.value.code == "invalid_timezone"
