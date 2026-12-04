"""Account deletion and CSV export for the signed-in user."""

import csv
import io
import re
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import Budget, Category, DeletedAccount, SavingsGoal, Transaction, User
from app.money import decimal_amount
from app.profile import account_was_deleted
from app.settings import Settings

_PLAIN_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
AUTH_DELETE_FAILED = "Local data was deleted, but the sign-in account was not. Retry deletion."


def csv_cell(value: str) -> str:
    """Stop spreadsheet formulas. A plain number, including a negative one, stays as-is."""
    if _PLAIN_NUMBER.fullmatch(value):
        return value
    if value.startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value


def _rows(headers: list[str], records: list[list[str]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(headers)
    for record in records:
        writer.writerow([csv_cell(field) for field in record])
    return buffer.getvalue()


def transactions_csv(session: Session) -> str:
    rows = session.execute(
        select(
            Transaction.occurred_on,
            Transaction.kind,
            Category.name,
            Transaction.amount_minor,
            Transaction.currency_code,
            Transaction.note,
        )
        .join(Category, (Category.user_id == Transaction.user_id) & (Category.id == Transaction.category_id))
        .order_by(Transaction.occurred_on, Transaction.id)
    )
    records: list[list[str]] = []
    for occurred_on, kind, name, amount_minor, currency, note in rows:
        code = str(currency).strip()
        records.append(
            [
                occurred_on.isoformat(),
                str(kind),
                str(name),
                decimal_amount(int(amount_minor), code),
                code,
                str(note),
            ]
        )
    return _rows(
        ["occurred_on", "kind", "category_name", "amount", "currency_code", "note"],
        records,
    )


def budgets_csv(session: Session) -> str:
    rows = session.execute(
        select(Budget.year, Budget.month, Category.name, Budget.amount_minor, Budget.currency_code)
        .join(Category, (Category.user_id == Budget.user_id) & (Category.id == Budget.category_id))
        .order_by(Budget.year, Budget.month, Category.name, Budget.id)
    )
    records: list[list[str]] = []
    for year, month, name, amount_minor, currency in rows:
        code = str(currency).strip()
        records.append([str(int(year)), str(int(month)), str(name), decimal_amount(int(amount_minor), code), code])
    return _rows(["year", "month", "category_name", "amount", "currency_code"], records)


def goals_csv(session: Session) -> str:
    rows = session.scalars(select(SavingsGoal).order_by(SavingsGoal.name, SavingsGoal.id))
    records: list[list[str]] = []
    for goal in rows:
        code = goal.currency_code.strip()
        target_date = goal.target_date.isoformat() if goal.target_date is not None else ""
        records.append(
            [
                goal.name,
                decimal_amount(int(goal.target_amount_minor), code),
                decimal_amount(int(goal.saved_amount_minor), code),
                code,
                target_date,
                "true" if goal.archived_at is not None else "false",
            ]
        )
    return _rows(
        ["name", "target_amount", "saved_amount", "currency_code", "target_date", "archived"],
        records,
    )


def _emails_match(stored: str, typed: str) -> bool:
    return stored.strip().casefold() == typed.strip().casefold()


def deletion_is_configured(settings: Settings) -> bool:
    return bool(settings.supabase_secret_key.strip() and settings.supabase_url.strip())


def delete_local_account(session: Session, user_id: UUID, email: str) -> None:
    """Remove the local user, or recognize a retry. Does not call Supabase."""
    user = session.get(User, user_id)
    if user is None:
        if account_was_deleted(session, user_id):
            return
        raise ApiError(404, "not_found", "Account was not found.")
    if not _emails_match(user.email, email):
        raise ApiError(422, "validation_error", "Type your account email to confirm deletion.")
    session.add(DeletedAccount(id=user_id))
    session.delete(user)
    session.flush()


def delete_auth_user(user_id: UUID, settings: Settings) -> None:
    secret = settings.supabase_secret_key.strip()
    base = settings.supabase_url.strip().rstrip("/")
    url = f"{base}/auth/v1/admin/users/{user_id}"
    try:
        response = httpx.delete(
            url,
            headers={
                "Authorization": f"Bearer {secret}",
                "apikey": secret,
                "Accept": "application/json",
            },
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        raise ApiError(502, "auth_delete_failed", AUTH_DELETE_FAILED) from exc
    if response.status_code not in {200, 204, 404}:
        raise ApiError(502, "auth_delete_failed", AUTH_DELETE_FAILED)
