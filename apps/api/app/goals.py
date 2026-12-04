"""Savings goals. Saved amount is a manual balance and may exceed the target."""

from datetime import UTC, date, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.entitlements import ensure_goal_create, lock_account
from app.errors import ApiError
from app.models import SavingsGoal, User
from app.money import trunc_div

MAX_MINOR = 100_000_000_000


def goal_progress(saved_minor: int, target_minor: int) -> tuple[int, int, int]:
    """Return progress basis points, amount still to save, and amount above the target.

    Progress uses truncation toward zero and may exceed 10000 when saved exceeds the target.
    """
    if isinstance(saved_minor, bool) or not isinstance(saved_minor, int):
        raise ApiError(422, "validation_error", "Amount must be a whole number of minor units.")
    if isinstance(target_minor, bool) or not isinstance(target_minor, int) or target_minor <= 0:
        raise ApiError(422, "validation_error", "Amount must be a whole number of minor units.")
    progress_bps = trunc_div(saved_minor * 10_000, target_minor)
    if saved_minor >= target_minor:
        return progress_bps, 0, saved_minor - target_minor
    return progress_bps, target_minor - saved_minor, 0


def _user_currency(session: Session, user_id: UUID) -> str:
    user = session.get(User, user_id)
    if user is None or user.currency_code is None:
        raise ApiError(422, "currency_required", "Choose a currency before adding a goal.")
    return user.currency_code.strip()


def _check_name(name: str) -> str:
    cleaned = name.strip()
    if len(cleaned) < 1 or len(cleaned) > 80:
        raise ApiError(422, "validation_error", "Goal name must be 1 to 80 characters.")
    return cleaned


def _check_saved(amount_minor: int) -> None:
    if isinstance(amount_minor, bool) or not isinstance(amount_minor, int):
        raise ApiError(422, "validation_error", "Amount must be a whole number of minor units.")
    if amount_minor < 0 or amount_minor > MAX_MINOR:
        raise ApiError(422, "validation_error", "Amount must be a whole number of minor units.")


def _check_target(amount_minor: int) -> None:
    if isinstance(amount_minor, bool) or not isinstance(amount_minor, int):
        raise ApiError(422, "validation_error", "Amount must be a whole number of minor units.")
    if amount_minor <= 0 or amount_minor > MAX_MINOR:
        raise ApiError(422, "validation_error", "Amount must be a whole number of minor units.")


def _payload(row: SavingsGoal) -> dict[str, object]:
    progress_bps, remaining_minor, above_target_minor = goal_progress(
        int(row.saved_amount_minor),
        int(row.target_amount_minor),
    )
    target_date = row.target_date.isoformat() if row.target_date is not None else None
    return {
        "id": row.id,
        "name": row.name,
        "currency_code": row.currency_code.strip(),
        "target_amount_minor": int(row.target_amount_minor),
        "saved_amount_minor": int(row.saved_amount_minor),
        "target_date": target_date,
        "archived": row.archived_at is not None,
        "progress_bps": progress_bps,
        "remaining_minor": remaining_minor,
        "above_target_minor": above_target_minor,
    }


def list_goals(session: Session, *, include_archived: bool) -> dict[str, object]:
    query = select(SavingsGoal).order_by(SavingsGoal.created_at, SavingsGoal.id)
    if not include_archived:
        query = query.where(SavingsGoal.archived_at.is_(None))
    rows = session.scalars(query).all()
    return {"goals": [_payload(row) for row in rows]}


def create_goal(
    session: Session,
    *,
    user_id: UUID,
    name: str,
    target_amount_minor: int,
    saved_amount_minor: int,
    target_date: date | None,
    currency_code: str | None,
) -> dict[str, object]:
    user = lock_account(session, user_id)
    ensure_goal_create(session, user)
    currency = _user_currency(session, user_id)
    if currency_code is not None and currency_code != currency:
        raise ApiError(422, "currency_mismatch", "Goal currency must match the account currency.")
    row = SavingsGoal(
        user_id=user_id,
        name=_check_name(name),
        currency_code=currency,
        target_amount_minor=target_amount_minor,
        saved_amount_minor=saved_amount_minor,
        target_date=target_date,
    )
    _check_target(target_amount_minor)
    _check_saved(saved_amount_minor)
    session.add(row)
    session.flush()
    session.refresh(row)
    return _payload(row)


def update_goal(
    session: Session,
    goal_id: int,
    *,
    name: str | None,
    target_amount_minor: int | None,
    saved_amount_minor: int | None,
    target_date: date | None,
    target_date_set: bool,
) -> dict[str, object]:
    row = session.get(SavingsGoal, goal_id)
    if row is None:
        raise ApiError(404, "not_found", "Goal was not found.")
    if name is not None:
        row.name = _check_name(name)
    if target_amount_minor is not None:
        _check_target(target_amount_minor)
        row.target_amount_minor = target_amount_minor
    if saved_amount_minor is not None:
        _check_saved(saved_amount_minor)
        row.saved_amount_minor = saved_amount_minor
    if target_date_set:
        row.target_date = target_date
    row.updated_at = datetime.now(UTC)
    session.flush()
    return _payload(row)


def unarchive_goal(session: Session, user_id: UUID, goal_id: int) -> dict[str, object]:
    row = session.get(SavingsGoal, goal_id)
    if row is None:
        raise ApiError(404, "not_found", "Goal was not found.")
    if row.archived_at is not None:
        user = lock_account(session, user_id)
        ensure_goal_create(session, user)
        row.archived_at = None
        row.updated_at = datetime.now(UTC)
        session.flush()
    return _payload(row)


def archive_goal(session: Session, goal_id: int) -> dict[str, object]:
    row = session.get(SavingsGoal, goal_id)
    if row is None:
        raise ApiError(404, "not_found", "Goal was not found.")
    now = datetime.now(UTC)
    if row.archived_at is None:
        row.archived_at = now
    row.updated_at = now
    session.flush()
    return _payload(row)
