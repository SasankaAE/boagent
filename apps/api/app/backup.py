"""Restore helpers.

When the live database is gone, an old dump can contain accounts whose Auth
users were deleted later. Reconcile the restored users with a complete Supabase
Auth listing. A failed or partial listing deletes nothing.

Stuck deletions, where the ledger was removed but the Auth user remains, are
not visible in that comparison. Replay a separately saved id file for those.

    python -m app.backup reconcile --dry-run
    python -m app.backup reconcile --apply
    python -m app.backup replay deleted-account-ids.txt
"""

import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from uuid import UUID

import httpx
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.db import AppSession
from app.settings import Settings, app_database_url, database_url_for_use, get_settings, production_requested

AUTH_PAGE_SIZE = 1000
AUTH_PAGE_LIMIT = 100
USAGE = """Usage:
  python -m app.backup reconcile --dry-run
  python -m app.backup reconcile --apply
  python -m app.backup replay deleted-account-ids.txt
"""


def format_deleted_account_ids(account_ids: Sequence[UUID]) -> str:
    return "".join(f"{account_id}\n" for account_id in account_ids)


def parse_deleted_account_ids(payload: str) -> list[UUID]:
    account_ids: list[UUID] = []
    for line in payload.splitlines():
        cleaned = line.strip()
        if not cleaned or cleaned.startswith("#"):
            continue
        account_ids.append(UUID(cleaned))
    return account_ids


class AuthLookupError(RuntimeError):
    """The Auth listing did not finish. Callers must not delete anything."""


def restored_users_absent_from_auth(
    restored_user_ids: Sequence[UUID],
    auth_user_ids: set[UUID],
) -> list[UUID]:
    """Users in the restored database whose Auth user is gone.

    A user who is still in Auth is kept. That includes a stuck deletion, where
    the sign-in account was never removed.
    """
    return sorted(
        (user_id for user_id in restored_user_ids if user_id not in auth_user_ids),
        key=str,
    )


def collect_auth_user_ids(fetch_page: Callable[[int], Mapping[str, object]]) -> set[UUID]:
    """Read every Auth user id. Stop with AuthLookupError unless the last page is short."""
    found: set[UUID] = set()
    for page in range(1, AUTH_PAGE_LIMIT + 1):
        try:
            body = fetch_page(page)
        except AuthLookupError:
            raise
        except Exception as exc:
            raise AuthLookupError("Auth lookup failed") from exc
        users = body.get("users") if isinstance(body, Mapping) else None
        if not isinstance(users, list) or len(users) > AUTH_PAGE_SIZE:
            raise AuthLookupError("Auth lookup was partial")
        for user in users:
            if not isinstance(user, Mapping) or "id" not in user:
                raise AuthLookupError("Auth lookup was partial")
            try:
                found.add(UUID(str(user["id"])))
            except ValueError as exc:
                raise AuthLookupError("Auth lookup was partial") from exc
        if len(users) < AUTH_PAGE_SIZE:
            return found
    raise AuthLookupError("Auth lookup was partial")


def fetch_auth_user_page(settings: Settings, page: int) -> Mapping[str, object]:
    if not settings.supabase_url.strip() or not settings.supabase_secret_key.strip():
        raise AuthLookupError("Auth lookup failed")
    try:
        response = httpx.get(
            f"{settings.supabase_url.rstrip('/')}/auth/v1/admin/users",
            params={"page": page, "per_page": AUTH_PAGE_SIZE},
            headers={
                "Authorization": f"Bearer {settings.supabase_secret_key}",
                "apikey": settings.supabase_secret_key,
            },
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        raise AuthLookupError("Auth lookup failed") from exc
    if response.status_code != 200:
        raise AuthLookupError("Auth lookup failed")
    body = response.json()
    if not isinstance(body, dict):
        raise AuthLookupError("Auth lookup was partial")
    return body


def reconcile_against_auth(
    restored_user_ids: Sequence[UUID],
    fetch_page: Callable[[int], Mapping[str, object]],
    session: Session | None,
    *,
    apply: bool,
) -> list[UUID]:
    """Return ids that are absent from Auth. Delete them only after a complete lookup."""
    auth_user_ids = collect_auth_user_ids(fetch_page)
    absent = restored_users_absent_from_auth(restored_user_ids, auth_user_ids)
    if apply:
        if session is None:
            raise RuntimeError("Applying a reconcile requires a database session")
        replay_deleted_accounts(session, absent)
    return absent


def replay_deleted_accounts(session: Session, account_ids: Sequence[UUID]) -> None:
    """Delete each account's ledger and record its id. Runs as boagent_app."""
    for account_id in account_ids:
        session.execute(
            text("select set_config('app.user_id', :value, true)"),
            {"value": str(account_id)},
        )
        session.execute(text("delete from users where id = :id"), {"id": account_id})
        session.execute(
            text(
                """
                insert into deleted_accounts (id)
                values (:id)
                on conflict (id) do nothing
                """
            ),
            {"id": account_id},
        )


def main(argv: Sequence[str] | None = None) -> None:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) == 2 and args[0] == "replay":
        _replay_file(args[1])
        return
    if args in (["reconcile", "--dry-run"], ["reconcile", "--apply"]):
        _reconcile(apply=args[1] == "--apply")
        return
    raise SystemExit(USAGE)


def _replay_file(path: str) -> None:
    account_ids = parse_deleted_account_ids(Path(path).read_text(encoding="utf-8"))
    engine = create_engine(app_database_url(), pool_pre_ping=True)
    session = AppSession(bind=engine)
    try:
        replay_deleted_accounts(session, account_ids)
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
        engine.dispose()


def list_restored_user_ids(settings: Settings | None = None) -> list[UUID]:
    """Read every restored user id. Forced RLS hides these rows from the app role."""
    current = settings or get_settings()
    bootstrap = database_url_for_use(
        current.bootstrap_database_url,
        production=production_requested(),
    )
    engine = create_engine(bootstrap, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            return [
                UUID(str(value))
                for value in connection.execute(text("select id from users order by id")).scalars()
            ]
    finally:
        engine.dispose()


def _reconcile(*, apply: bool) -> None:
    settings = get_settings()
    auth_user_ids = collect_auth_user_ids(lambda page: fetch_auth_user_page(settings, page))
    absent = restored_users_absent_from_auth(list_restored_user_ids(settings), auth_user_ids)
    if not apply:
        print(format_deleted_account_ids(absent), end="")
        print(f"# dry-run {len(absent)} account(s) would be removed")
        return
    engine = create_engine(app_database_url(settings), pool_pre_ping=True)
    session = AppSession(bind=engine)
    try:
        replay_deleted_accounts(session, absent)
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
        engine.dispose()


if __name__ == "__main__":
    main()
