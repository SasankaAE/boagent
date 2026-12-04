"""Monthly report assembly. Rules stay in the pure optimization module."""

from datetime import UTC, date, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import Budget, Category, SavingsGoal, Transaction, User
from app.optimization import CategoryFact, GoalFact, limit_for_plan, local_today, month_status, recommend


def clock() -> datetime:
    return datetime.now(UTC)


def _check_month(year: int, month: int) -> None:
    if month < 1 or month > 12 or year < 2000 or year > 2100:
        raise ApiError(422, "validation_error", "Month filter is invalid.")


def _bounds(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return start, end


def _facts(session: Session, year: int, month: int) -> tuple[list[CategoryFact], list[GoalFact]]:
    start, end = _bounds(year, month)
    spent = {
        int(category_id): int(total)
        for category_id, total in session.execute(
            select(Transaction.category_id, func.coalesce(func.sum(Transaction.amount_minor), 0))
            .where(
                Transaction.kind == "expense",
                Transaction.occurred_on >= start,
                Transaction.occurred_on < end,
            )
            .group_by(Transaction.category_id)
        ).all()
    }
    budgets = {
        row.category_id: int(row.amount_minor)
        for row in session.scalars(select(Budget).where(Budget.year == year, Budget.month == month)).all()
    }
    categories = [
        CategoryFact(
            category_id=row.id,
            name=row.name,
            kind=row.kind,
            is_discretionary=row.is_discretionary,
            spent_minor=spent.get(row.id, 0),
            budget_minor=budgets.get(row.id),
        )
        for row in session.scalars(select(Category)).all()
    ]
    goals = [
        GoalFact(goal_id=row.id, name=row.name, created_at=row.created_at)
        for row in session.scalars(select(SavingsGoal).where(SavingsGoal.archived_at.is_(None))).all()
    ]
    return categories, goals


def category_lines(session: Session, year: int, month: int) -> list[dict[str, object]]:
    start, end = _bounds(year, month)
    totals = {
        (int(category_id), str(kind)): int(total)
        for category_id, kind, total in session.execute(
            select(
                Transaction.category_id,
                Transaction.kind,
                func.coalesce(func.sum(Transaction.amount_minor), 0),
            )
            .where(Transaction.occurred_on >= start, Transaction.occurred_on < end)
            .group_by(Transaction.category_id, Transaction.kind)
        ).all()
    }
    budgets = {
        int(row.category_id): int(row.amount_minor)
        for row in session.scalars(select(Budget).where(Budget.year == year, Budget.month == month)).all()
    }
    lines: list[dict[str, object]] = []
    for row in session.scalars(select(Category).order_by(Category.id)).all():
        amount = totals.get((row.id, row.kind), 0)
        budget = budgets.get(row.id) if row.kind == "expense" else None
        if amount == 0 and budget is None:
            continue
        lines.append(
            {
                "category_id": row.id,
                "name": row.name,
                "kind": row.kind,
                "archived": row.archived_at is not None,
                "amount_minor": amount,
                "budget_minor": budget,
            }
        )
    return lines


def recommendation_fields(
    session: Session,
    user: User,
    *,
    year: int,
    month: int,
    income_minor: int,
    expense_minor: int,
    now: datetime | None = None,
) -> dict[str, object]:
    moment = clock() if now is None else now
    status = month_status(year, month, local_today(moment, user.timezone))
    categories, goals = _facts(session, year, month)
    ordered = recommend(
        status=status,
        income_minor=income_minor,
        expense_minor=expense_minor,
        currency_code=user.currency_code.strip() if user.currency_code else "",
        target_percent=user.savings_target_percent,
        categories=categories,
        goals=goals,
    )
    visible, omitted = limit_for_plan(ordered, user.plan)
    return {
        "status": status,
        "recommendations": visible,
        "recommendations_omitted": omitted,
    }
