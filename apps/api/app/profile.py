"""Profile reads, first-login provisioning, and the currency lock."""

from datetime import UTC, datetime
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import Budget, Category, DeletedAccount, SavingsGoal, Transaction, User

SEED_CATEGORIES: tuple[tuple[str, str, bool], ...] = (
    ("Salary", "income", False),
    ("Other income", "income", False),
    ("Housing", "expense", False),
    ("Utilities", "expense", False),
    ("Health", "expense", False),
    ("Food", "expense", True),
    ("Transport", "expense", True),
    ("Personal", "expense", True),
    ("Other", "expense", True),
)


def currency_is_locked(*, transactions: int, budgets: int, goals: int) -> bool:
    return transactions > 0 or budgets > 0 or goals > 0


def require_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except ZoneInfoNotFoundError as exc:
        raise ApiError(422, "invalid_timezone", "Timezone must be a valid IANA name.") from exc
    if value not in available_timezones():
        raise ApiError(422, "invalid_timezone", "Timezone must be a valid IANA name.")
    return value


def money_row_counts(session: Session) -> tuple[int, int, int]:
    transactions = session.scalar(select(func.count()).select_from(Transaction)) or 0
    budgets = session.scalar(select(func.count()).select_from(Budget)) or 0
    goals = session.scalar(select(func.count()).select_from(SavingsGoal)) or 0
    return int(transactions), int(budgets), int(goals)


def lock_state(session: Session) -> bool:
    transactions, budgets, goals = money_row_counts(session)
    return currency_is_locked(transactions=transactions, budgets=budgets, goals=goals)


def account_was_deleted(session: Session, user_id: UUID) -> bool:
    return session.get(DeletedAccount, user_id) is not None


def provision_if_absent(session: Session, user_id: UUID, email: str) -> User:
    if account_was_deleted(session, user_id):
        raise ApiError(403, "account_deleted", "This account was deleted.")
    existing = session.get(User, user_id)
    if existing is not None:
        return existing
    user = User(id=user_id, email=email, plan="free")
    session.add(user)
    session.flush()
    for name, kind, discretionary in SEED_CATEGORIES:
        session.add(
            Category(
                user_id=user_id,
                name=name,
                kind=kind,
                is_discretionary=discretionary,
            )
        )
    session.flush()
    return user


def apply_profile_patch(
    session: Session,
    user: User,
    *,
    display_name: str | None,
    timezone_name: str | None,
    currency_code: str | None,
    savings_target_percent: int | None,
) -> None:
    if display_name is not None:
        user.display_name = display_name
    if timezone_name is not None:
        user.timezone = require_timezone(timezone_name)
    if currency_code is not None:
        current = user.currency_code.strip() if user.currency_code else None
        if currency_code != current and lock_state(session):
            raise ApiError(409, "currency_locked", "Currency is locked because money rows exist.")
        user.currency_code = currency_code
    if savings_target_percent is not None:
        user.savings_target_percent = savings_target_percent
    user.updated_at = datetime.now(UTC)


def profile_payload(user: User, *, currency_locked: bool) -> dict[str, object]:
    currency = user.currency_code.strip() if user.currency_code else None
    return {
        "id": str(user.id),
        "email": user.email,
        "display_name": user.display_name,
        "timezone": user.timezone,
        "currency_code": currency,
        "savings_target_percent": user.savings_target_percent,
        "plan": user.plan,
        "currency_locked": currency_locked,
    }
