"""Categories and transactions. Amounts stay in minor units."""

from datetime import UTC, date, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.entitlements import (
    ensure_category_create,
    ensure_transaction_create,
    ensure_transaction_edit,
    lock_account,
)
from app.errors import ApiError
from app.models import Category, Transaction, User

MAX_MINOR = 100_000_000_000


def category_payload(row: Category) -> dict[str, object]:
    return {
        "id": row.id,
        "name": row.name,
        "kind": row.kind,
        "is_discretionary": row.is_discretionary,
        "archived_at": row.archived_at.isoformat() if row.archived_at else None,
    }


def transaction_payload(row: Transaction, category_name: str) -> dict[str, object]:
    return {
        "id": row.id,
        "category_id": row.category_id,
        "category_name": category_name,
        "kind": row.kind,
        "amount_minor": row.amount_minor,
        "currency_code": row.currency_code.strip(),
        "occurred_on": row.occurred_on.isoformat(),
        "note": row.note,
    }


def list_categories(session: Session, *, include_archived: bool) -> list[dict[str, object]]:
    query = select(Category).order_by(Category.kind, Category.name, Category.id)
    if not include_archived:
        query = query.where(Category.archived_at.is_(None))
    return [category_payload(row) for row in session.scalars(query)]


def create_category(
    session: Session,
    *,
    user_id: UUID,
    name: str,
    kind: str,
    is_discretionary: bool,
) -> dict[str, object]:
    cleaned = name.strip()
    if not cleaned or kind not in {"income", "expense"}:
        raise ApiError(422, "validation_error", "Category name and kind are invalid.")
    user = lock_account(session, user_id)
    ensure_category_create(session, user)
    row = Category(user_id=user_id, name=cleaned, kind=kind, is_discretionary=is_discretionary)
    session.add(row)
    try:
        session.flush()
    except IntegrityError as exc:
        raise ApiError(422, "duplicate_name", "A category with that name already exists.") from exc
    return category_payload(row)


def update_category(
    session: Session,
    category_id: int,
    *,
    user_id: UUID,
    name: str | None,
    is_discretionary: bool | None,
    archived: bool | None,
) -> dict[str, object]:
    row = session.get(Category, category_id)
    if row is None:
        raise ApiError(404, "not_found", "Category was not found.")
    if archived is False and row.archived_at is not None:
        user = lock_account(session, user_id)
        ensure_category_create(session, user)
    if name is not None:
        cleaned = name.strip()
        if not cleaned:
            raise ApiError(422, "validation_error", "Category name and kind are invalid.")
        row.name = cleaned
    if is_discretionary is not None:
        row.is_discretionary = is_discretionary
    if archived is True and row.archived_at is None:
        row.archived_at = datetime.now(UTC)
    if archived is False:
        row.archived_at = None
    try:
        session.flush()
    except IntegrityError as exc:
        raise ApiError(422, "duplicate_name", "A category with that name already exists.") from exc
    return category_payload(row)


def _user_currency(session: Session, user_id: UUID) -> str:
    user = session.get(User, user_id)
    if user is None or user.currency_code is None:
        raise ApiError(422, "currency_required", "Choose a currency before adding a transaction.")
    return user.currency_code.strip()


def _category_for_transaction(session: Session, category_id: int, kind: str, *, allow_archived: bool) -> Category:
    row = session.get(Category, category_id)
    if row is None:
        raise ApiError(404, "not_found", "Category was not found.")
    if row.kind != kind:
        raise ApiError(422, "kind_mismatch", "Transaction kind must match the category.")
    if row.archived_at is not None and not allow_archived:
        raise ApiError(422, "archived_category", "Archived categories cannot be used for a new transaction.")
    return row


def _check_amount(amount_minor: int) -> None:
    if isinstance(amount_minor, bool) or not isinstance(amount_minor, int):
        raise ApiError(422, "validation_error", "Amount must be a positive integer in minor units.")
    if amount_minor <= 0 or amount_minor > MAX_MINOR:
        raise ApiError(422, "validation_error", "Amount must be a positive integer in minor units.")


def _check_note(note: str) -> str:
    if len(note) > 500:
        raise ApiError(422, "validation_error", "Note must be 500 characters or fewer.")
    return note


def list_transactions(
    session: Session,
    *,
    year: int,
    month: int,
    offset: int,
    limit: int,
    category_id: int | None = None,
) -> dict[str, object]:
    if month < 1 or month > 12 or year < 2000 or year > 2100:
        raise ApiError(422, "validation_error", "Month filter is invalid.")
    if offset < 0 or limit < 1 or limit > 100:
        raise ApiError(422, "validation_error", "Page size must be from 1 to 100.")
    start = date(year, month, 1)
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    window = (Transaction.occurred_on >= start) & (Transaction.occurred_on < end)
    if category_id is not None:
        window = window & (Transaction.category_id == category_id)
    total = session.scalar(select(func.count()).select_from(Transaction).where(window)) or 0
    rows = session.execute(
        select(Transaction, Category.name)
        .join(Category, Category.id == Transaction.category_id)
        .where(window)
        .order_by(Transaction.occurred_on.desc(), Transaction.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return {
        "items": [transaction_payload(row, name) for row, name in rows],
        "total": int(total),
    }


def create_transaction(
    session: Session,
    *,
    user_id: UUID,
    category_id: int,
    kind: str,
    amount_minor: int,
    occurred_on: date,
    note: str,
    currency_code: str | None,
) -> dict[str, object]:
    user = lock_account(session, user_id)
    ensure_transaction_create(session, user, occurred_on)
    currency = _user_currency(session, user_id)
    if currency_code is not None and currency_code != currency:
        raise ApiError(422, "currency_mismatch", "Transaction currency must match the account currency.")
    _check_amount(amount_minor)
    category = _category_for_transaction(session, category_id, kind, allow_archived=False)
    row = Transaction(
        user_id=user_id,
        category_id=category.id,
        kind=kind,
        amount_minor=amount_minor,
        currency_code=currency,
        occurred_on=occurred_on,
        note=_check_note(note),
    )
    session.add(row)
    try:
        session.flush()
    except IntegrityError as exc:
        raise ApiError(422, "invalid_transaction", "Transaction does not match a category you own.") from exc
    return transaction_payload(row, category.name)


def update_transaction(
    session: Session,
    transaction_id: int,
    *,
    user_id: UUID,
    category_id: int | None,
    kind: str | None,
    amount_minor: int | None,
    occurred_on: date | None,
    note: str | None,
    currency_code: str | None,
) -> dict[str, object]:
    row = session.get(Transaction, transaction_id)
    if row is None:
        raise ApiError(404, "not_found", "Transaction was not found.")
    user = lock_account(session, user_id)
    next_day = occurred_on if occurred_on is not None else row.occurred_on
    ensure_transaction_edit(session, user, row.occurred_on, next_day)
    currency = _user_currency(session, user_id)
    if currency_code is not None and currency_code != currency:
        raise ApiError(422, "currency_mismatch", "Transaction currency must match the account currency.")
    next_kind = kind if kind is not None else row.kind
    next_category = category_id if category_id is not None else row.category_id
    if amount_minor is not None:
        _check_amount(amount_minor)
        row.amount_minor = amount_minor
    if note is not None:
        row.note = _check_note(note)
    if occurred_on is not None:
        row.occurred_on = occurred_on
    if category_id is not None or kind is not None:
        category = _category_for_transaction(session, next_category, next_kind, allow_archived=True)
        row.category_id = category.id
        row.kind = next_kind
    else:
        current = session.get(Category, row.category_id)
        if current is None:
            raise ApiError(404, "not_found", "Category was not found.")
        category = current
    row.currency_code = currency
    try:
        session.flush()
    except IntegrityError as exc:
        raise ApiError(422, "invalid_transaction", "Transaction does not match a category you own.") from exc
    return transaction_payload(row, category.name)


def delete_transaction(session: Session, transaction_id: int) -> None:
    row = session.get(Transaction, transaction_id)
    if row is None:
        raise ApiError(404, "not_found", "Transaction was not found.")
    session.delete(row)
