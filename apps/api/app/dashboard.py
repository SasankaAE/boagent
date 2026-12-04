"""Month totals. Amounts and the savings rate stay integers."""

from datetime import date
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import Transaction, User
from app.money import savings_rate_bps


def _check_month(year: int, month: int) -> None:
    if month < 1 or month > 12 or year < 2000 or year > 2100:
        raise ApiError(422, "validation_error", "Month filter is invalid.")


def _month_bounds(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return start, end


def _sum_kind(session: Session, kind: str, start: date, end: date) -> int:
    total = session.scalar(
        select(func.coalesce(func.sum(Transaction.amount_minor), 0)).where(
            Transaction.kind == kind,
            Transaction.occurred_on >= start,
            Transaction.occurred_on < end,
        )
    )
    return int(total or 0)


def month_dashboard(session: Session, *, user_id: UUID, year: int, month: int) -> dict[str, object]:
    _check_month(year, month)
    user = session.get(User, user_id)
    if user is None or user.currency_code is None:
        raise ApiError(422, "currency_required", "Choose a currency before opening the dashboard.")
    start, end = _month_bounds(year, month)
    income = _sum_kind(session, "income", start, end)
    expenses = _sum_kind(session, "expense", start, end)
    balance = income - expenses
    return {
        "year": year,
        "month": month,
        "currency_code": user.currency_code.strip(),
        "income_minor": income,
        "expense_minor": expenses,
        "balance_minor": balance,
        "savings_rate_bps": savings_rate_bps(balance, income),
    }
