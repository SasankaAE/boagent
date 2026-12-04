"""Free and Pro write limits. Reads are not limited."""

from datetime import UTC, date, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import Category, SavingsGoal, Transaction, User
from app.optimization import local_today

FREE_TRANSACTIONS_PER_MONTH = 80
PRO_TRANSACTIONS_PER_MONTH = 2_000
FREE_CATEGORIES = 10
PRO_CATEGORIES = 50
FREE_ACTIVE_GOALS = 1
PRO_ACTIVE_GOALS = 20
PRO_HISTORY_MONTHS = 24


def clock() -> datetime:
    return datetime.now(UTC)


def plan_limit() -> ApiError:
    return ApiError(403, "plan_limit", "This action is not included in the current plan.")


def lock_account(session: Session, user_id: UUID) -> User:
    user = session.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:
        raise ApiError(401, "invalid_token", "Access token was rejected.")
    return user


def _month_index(year: int, month: int) -> int:
    return year * 12 + (month - 1)


def month_is_writable(plan: str, today: date, year: int, month: int) -> bool:
    current = _month_index(today.year, today.month)
    target = _month_index(year, month)
    if target > current:
        return False
    if plan == "pro":
        return target >= current - PRO_HISTORY_MONTHS
    return target == current


def ensure_month_writable(user: User, year: int, month: int) -> None:
    today = local_today(clock(), user.timezone)
    if not month_is_writable(user.plan, today, year, month):
        raise plan_limit()


def _bounds(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return start, end


def _transaction_count(session: Session, year: int, month: int) -> int:
    start, end = _bounds(year, month)
    total = session.scalar(
        select(func.count()).select_from(Transaction).where(
            Transaction.occurred_on >= start,
            Transaction.occurred_on < end,
        )
    )
    return int(total or 0)


def _transaction_cap(plan: str) -> int:
    if plan == "pro":
        return PRO_TRANSACTIONS_PER_MONTH
    return FREE_TRANSACTIONS_PER_MONTH


def ensure_transaction_create(session: Session, user: User, occurred_on: date) -> None:
    ensure_month_writable(user, occurred_on.year, occurred_on.month)
    if _transaction_count(session, occurred_on.year, occurred_on.month) >= _transaction_cap(user.plan):
        raise plan_limit()


def ensure_transaction_edit(session: Session, user: User, current_day: date, next_day: date) -> None:
    ensure_month_writable(user, current_day.year, current_day.month)
    ensure_month_writable(user, next_day.year, next_day.month)
    same_month = (current_day.year, current_day.month) == (next_day.year, next_day.month)
    if same_month:
        return
    if _transaction_count(session, next_day.year, next_day.month) >= _transaction_cap(user.plan):
        raise plan_limit()


def _active_categories(session: Session) -> int:
    total = session.scalar(
        select(func.count()).select_from(Category).where(Category.archived_at.is_(None))
    )
    return int(total or 0)


def _category_cap(plan: str) -> int:
    if plan == "pro":
        return PRO_CATEGORIES
    return FREE_CATEGORIES


def ensure_category_create(session: Session, user: User) -> None:
    if _active_categories(session) >= _category_cap(user.plan):
        raise plan_limit()


def _active_goals(session: Session) -> int:
    total = session.scalar(
        select(func.count()).select_from(SavingsGoal).where(SavingsGoal.archived_at.is_(None))
    )
    return int(total or 0)


def _goal_cap(plan: str) -> int:
    if plan == "pro":
        return PRO_ACTIVE_GOALS
    return FREE_ACTIVE_GOALS


def ensure_goal_create(session: Session, user: User) -> None:
    if _active_goals(session) >= _goal_cap(user.plan):
        raise plan_limit()
