"""Monthly expense budgets. Amounts stay in minor units."""

from datetime import date
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.entitlements import ensure_month_writable, lock_account
from app.errors import ApiError
from app.models import Budget, Category, Transaction, User

MAX_MINOR = 100_000_000_000


def _user_currency(session: Session, user_id: UUID) -> str:
    user = session.get(User, user_id)
    if user is None or user.currency_code is None:
        raise ApiError(422, "currency_required", "Choose a currency before adding a budget.")
    return user.currency_code.strip()


def _check_month(year: int, month: int) -> None:
    if month < 1 or month > 12 or year < 2000 or year > 2100:
        raise ApiError(422, "validation_error", "Month filter is invalid.")


def _check_amount(amount_minor: int) -> None:
    if isinstance(amount_minor, bool) or not isinstance(amount_minor, int):
        raise ApiError(422, "validation_error", "Amount must be a whole number of minor units.")
    if amount_minor < 0 or amount_minor > MAX_MINOR:
        raise ApiError(422, "validation_error", "Amount must be a whole number of minor units.")


def _month_bounds(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return start, end


def _spent_by_category(session: Session, year: int, month: int) -> dict[int, int]:
    start, end = _month_bounds(year, month)
    rows = session.execute(
        select(Transaction.category_id, func.coalesce(func.sum(Transaction.amount_minor), 0))
        .where(
            Transaction.kind == "expense",
            Transaction.occurred_on >= start,
            Transaction.occurred_on < end,
        )
        .group_by(Transaction.category_id)
    ).all()
    return {int(category_id): int(total) for category_id, total in rows}


def list_budgets(session: Session, *, year: int, month: int) -> dict[str, object]:
    _check_month(year, month)
    categories = session.scalars(
        select(Category).where(Category.kind == "expense").order_by(Category.name, Category.id)
    ).all()
    stored = {
        row.category_id: row
        for row in session.scalars(select(Budget).where(Budget.year == year, Budget.month == month)).all()
    }
    spent = _spent_by_category(session, year, month)
    items: list[dict[str, object]] = []
    for category in categories:
        budget = stored.get(category.id)
        spent_minor = spent.get(category.id, 0)
        if category.archived_at is not None and budget is None and spent_minor == 0:
            continue
        items.append(
            {
                "category_id": category.id,
                "category_name": category.name,
                "budget_amount_minor": None if budget is None else int(budget.amount_minor),
                "spent_minor": spent_minor,
            }
        )
    return {"year": year, "month": month, "items": items}


def upsert_budget(
    session: Session,
    *,
    user_id: UUID,
    category_id: int,
    year: int,
    month: int,
    amount_minor: int,
    currency_code: str | None,
) -> dict[str, object]:
    _check_month(year, month)
    _check_amount(amount_minor)
    user = lock_account(session, user_id)
    ensure_month_writable(user, year, month)
    currency = _user_currency(session, user_id)
    if currency_code is not None and currency_code != currency:
        raise ApiError(422, "currency_mismatch", "Budget currency must match the account currency.")
    category = session.get(Category, category_id)
    if category is None:
        raise ApiError(404, "not_found", "Category was not found.")
    if category.kind != "expense":
        raise ApiError(422, "kind_mismatch", "Budgets apply only to expense categories.")
    row = session.scalar(
        select(Budget).where(
            Budget.category_id == category.id,
            Budget.year == year,
            Budget.month == month,
        )
    )
    if row is None:
        row = Budget(
            user_id=user_id,
            category_id=category.id,
            kind="expense",
            currency_code=currency,
            year=year,
            month=month,
            amount_minor=amount_minor,
        )
        session.add(row)
    else:
        row.amount_minor = amount_minor
        row.currency_code = currency
        row.kind = "expense"
    try:
        session.flush()
    except IntegrityError as exc:
        raise ApiError(422, "invalid_budget", "Budget does not match an expense category you own.") from exc
    spent = _spent_by_category(session, year, month).get(category.id, 0)
    return {
        "category_id": category.id,
        "category_name": category.name,
        "year": year,
        "month": month,
        "budget_amount_minor": int(row.amount_minor),
        "spent_minor": spent,
        "currency_code": currency,
    }


def delete_budget(session: Session, *, category_id: int, year: int, month: int) -> None:
    _check_month(year, month)
    category = session.get(Category, category_id)
    if category is None:
        raise ApiError(404, "not_found", "Budget was not found.")
    row = session.scalar(
        select(Budget).where(
            Budget.category_id == category.id,
            Budget.year == year,
            Budget.month == month,
        )
    )
    if row is None:
        raise ApiError(404, "not_found", "Budget was not found.")
    session.delete(row)
