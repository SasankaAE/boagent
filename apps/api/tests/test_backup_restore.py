import os
import shutil
import subprocess
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.engine.url import make_url

from app.backup import format_deleted_account_ids, main, parse_deleted_account_ids, replay_deleted_accounts
from app.db import AppSession

REPO_ROOT = Path(__file__).resolve().parents[3]
SRC = "boagent_restore_src"
OLD_DST = "boagent_restore_old"
AFTER_DST = "boagent_restore_after"
DATABASES = (SRC, OLD_DST, AFTER_DST)


def test_replay_command_requires_an_id_file() -> None:
    with pytest.raises(SystemExit, match="deleted-account-ids.txt"):
        main([])


def test_deleted_account_ids_round_trip_outside_the_dump() -> None:
    account_id = uuid4()
    parsed = parse_deleted_account_ids(format_deleted_account_ids([account_id]) + "# note\n")
    assert parsed == [account_id]


def test_old_backup_does_not_keep_accounts_deleted_later(tmp_path: Path) -> None:
    owner_url = make_url(os.environ.get("DATABASE_URL") or _settings_url("database_url"))
    app_url = make_url(os.environ.get("DATABASE_URL_APP") or _settings_url("database_url_app"))
    if owner_url.host not in {"localhost", "127.0.0.1"}:
        pytest.fail("The restore drill runs only against local Postgres")
    bootstrap = create_engine(
        owner_url.set(drivername="postgresql+psycopg", username="postgres", password="postgres", database="postgres"),
        isolation_level="AUTOCOMMIT",
        pool_pre_ping=True,
    )
    deleted = uuid4()
    kept = uuid4()
    id_file = tmp_path / "deleted-account-ids.txt"
    old_dump = tmp_path / "before-deletion.dump"
    after_dump = tmp_path / "after-deletion.dump"
    try:
        with bootstrap.connect() as admin:
            for name in DATABASES:
                _recreate(admin, name)
                _grant_database(admin, name)
            for name in DATABASES:
                _grant_schema(owner_url, name)
        _migrate(owner_url, SRC)
        src_app = _engine(app_url, SRC)
        src_owner = _engine(owner_url, SRC)
        _seed(src_app, deleted, "restore-deleted@example.com", 1500)
        _seed(src_app, kept, "restore-kept@example.com", 2500)
        _dump(owner_url, SRC, old_dump)
        _delete_account(src_app, deleted)
        saved = _marker_ids(src_owner)
        id_file.write_text(format_deleted_account_ids(saved), encoding="utf-8")
        _dump(owner_url, SRC, after_dump)
        assert deleted in saved
        assert kept not in saved
        assert str(deleted) in id_file.read_text(encoding="utf-8")

        _restore(owner_url, OLD_DST, old_dump)
        old_app = _engine(app_url, OLD_DST)
        old_owner = _engine(owner_url, OLD_DST)
        assert _amount(old_app, deleted) == 1500
        assert _amount(old_app, kept) == 2500
        replay_session = AppSession(bind=old_app)
        replay_deleted_accounts(replay_session, parse_deleted_account_ids(id_file.read_text(encoding="utf-8")))
        replay_session.commit()
        replay_session.close()
        assert _amount(old_app, deleted) is None
        assert _rows(old_app, deleted, "categories") == 0
        assert _rows(old_app, deleted, "budgets") == 0
        assert _amount(old_app, kept) == 2500
        assert _marker_ids(old_owner) == [deleted]
        _assert_restore_shape(old_owner)

        _restore(owner_url, AFTER_DST, after_dump)
        after_app = _engine(app_url, AFTER_DST)
        after_owner = _engine(owner_url, AFTER_DST)
        assert _amount(after_app, deleted) is None
        assert _amount(after_app, kept) == 2500
        assert _marker_ids(after_owner) == [deleted]
        _assert_restore_shape(after_owner)
    finally:
        with bootstrap.connect() as admin:
            for name in DATABASES:
                _drop(admin, name)
        bootstrap.dispose()


def _settings_url(field: str) -> str:
    from app.settings import get_settings

    value = str(getattr(get_settings(), field))
    if not value:
        pytest.fail(f"{field} is required for the restore drill")
    return value


def _engine(base: object, database: str) -> Engine:
    return create_engine(
        base.set(database=database).render_as_string(hide_password=False),  # type: ignore[attr-defined]
        pool_pre_ping=True,
    )


def _recreate(admin: object, name: str) -> None:
    _check_name(name)
    admin.execute(  # type: ignore[attr-defined]
        text(
            """
            select pg_terminate_backend(pid)
            from pg_stat_activity
            where datname = :name and pid <> pg_backend_pid()
            """
        ),
        {"name": name},
    )
    admin.execute(text(f"drop database if exists {name}"))  # type: ignore[attr-defined]
    admin.execute(text(f"create database {name}"))  # type: ignore[attr-defined]


def _drop(admin: object, name: str) -> None:
    _check_name(name)
    admin.execute(  # type: ignore[attr-defined]
        text(
            """
            select pg_terminate_backend(pid)
            from pg_stat_activity
            where datname = :name and pid <> pg_backend_pid()
            """
        ),
        {"name": name},
    )
    admin.execute(text(f"drop database if exists {name}"))  # type: ignore[attr-defined]


def _grant_database(admin: object, name: str) -> None:
    _check_name(name)
    admin.execute(text(f"grant connect, create on database {name} to boagent_owner"))  # type: ignore[attr-defined]
    admin.execute(text(f"grant connect on database {name} to boagent_app"))  # type: ignore[attr-defined]


def _grant_schema(owner_url: object, name: str) -> None:
    engine = create_engine(
        owner_url.set(  # type: ignore[attr-defined]
            drivername="postgresql+psycopg",
            username="postgres",
            password="postgres",
            database=name,
        ),
        isolation_level="AUTOCOMMIT",
    )
    with engine.connect() as connection:
        connection.execute(text("grant usage, create on schema public to boagent_owner"))
        connection.execute(text("grant usage on schema public to boagent_app"))
    engine.dispose()


def _migrate(owner_url: object, database: str) -> None:
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = owner_url.set(database=database).render_as_string(hide_password=False)  # type: ignore[attr-defined]
    try:
        command.upgrade(Config("alembic.ini"), "head")
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous


def _seed(engine: Engine, user_id: UUID, email: str, amount: int) -> None:
    session = AppSession(bind=engine)
    session.execute(text("select set_config('app.user_id', :value, true)"), {"value": str(user_id)})
    session.execute(
        text(
            """
            insert into users (id, email, currency_code, plan)
            values (:id, :email, 'USD', 'free')
            """
        ),
        {"id": user_id, "email": email},
    )
    category_id = session.execute(
        text(
            """
            insert into categories (user_id, name, kind, is_discretionary)
            values (:id, 'Food', 'expense', true)
            returning id
            """
        ),
        {"id": user_id},
    ).scalar_one()
    session.execute(
        text(
            """
            insert into transactions (
              user_id, category_id, kind, amount_minor, currency_code, occurred_on, note
            ) values (
              :id, :category_id, 'expense', :amount, 'USD', '2026-12-01', 'restore-drill'
            )
            """
        ),
        {"id": user_id, "category_id": category_id, "amount": amount},
    )
    session.execute(
        text(
            """
            insert into budgets (
              user_id, category_id, kind, currency_code, year, month, amount_minor
            ) values (
              :id, :category_id, 'expense', 'USD', 2026, 12, :amount
            )
            """
        ),
        {"id": user_id, "category_id": category_id, "amount": amount},
    )
    session.commit()
    session.close()


def _delete_account(engine: Engine, user_id: UUID) -> None:
    session = AppSession(bind=engine)
    session.execute(text("select set_config('app.user_id', :value, true)"), {"value": str(user_id)})
    session.execute(text("delete from users where id = :id"), {"id": user_id})
    session.execute(text("insert into deleted_accounts (id) values (:id)"), {"id": user_id})
    session.commit()
    session.close()


def _marker_ids(engine: Engine) -> list[UUID]:
    with engine.connect() as connection:
        values = connection.execute(text("select id from deleted_accounts order by id")).scalars()
        return [UUID(str(value)) for value in values]


def _amount(engine: Engine, user_id: UUID) -> int | None:
    session = AppSession(bind=engine)
    session.execute(text("select set_config('app.user_id', :value, true)"), {"value": str(user_id)})
    value = session.execute(
        text("select amount_minor from transactions where user_id = :id"),
        {"id": user_id},
    ).scalar_one_or_none()
    session.rollback()
    session.close()
    if value is None:
        return None
    return int(value)


def _rows(engine: Engine, user_id: UUID, table: str) -> int:
    if table not in {"categories", "budgets"}:
        raise AssertionError(table)
    session = AppSession(bind=engine)
    session.execute(text("select set_config('app.user_id', :value, true)"), {"value": str(user_id)})
    value = session.execute(
        text(f"select count(*) from {table} where user_id = :id"),
        {"id": user_id},
    ).scalar_one()
    session.rollback()
    session.close()
    return int(value)


def _assert_restore_shape(engine: Engine) -> None:
    with engine.connect() as connection:
        roles = {
            str(row.rolname): row
            for row in connection.execute(
                text(
                    """
                    select rolname, rolsuper, rolbypassrls
                    from pg_roles
                    where rolname in ('boagent_owner', 'boagent_app')
                    """
                )
            )
        }
        assert set(roles) == {"boagent_owner", "boagent_app"}
        assert all(row.rolsuper is False and row.rolbypassrls is False for row in roles.values())
        forced = {
            str(row.relname): bool(row.relforcerowsecurity)
            for row in connection.execute(
                text(
                    """
                    select relname, relforcerowsecurity
                    from pg_class
                    where relname in (
                      'users', 'categories', 'transactions', 'budgets',
                      'savings_goals', 'deleted_accounts'
                    )
                    """
                )
            )
        }
        assert forced == {
            "users": True,
            "categories": True,
            "transactions": True,
            "budgets": True,
            "savings_goals": True,
            "deleted_accounts": True,
        }
        owners = {
            str(row.relname): str(row.owner_name)
            for row in connection.execute(
                text(
                    """
                    select relname, pg_get_userbyid(relowner) as owner_name
                    from pg_class
                    where relname in (
                      'users', 'categories', 'transactions', 'budgets',
                      'savings_goals', 'deleted_accounts'
                    )
                    """
                )
            )
        }
        assert set(owners.values()) == {"boagent_owner"}
        keys = {
            str(row.conname): str(row.confdeltype)
            for row in connection.execute(
                text(
                    """
                    select conname, confdeltype
                    from pg_constraint
                    where conname in ('transactions_category_fkey', 'budgets_category_fkey')
                    """
                )
            )
        }
        assert keys == {"transactions_category_fkey": "a", "budgets_category_fkey": "a"}


def _dump(owner_url: object, database: str, destination: Path) -> None:
    _run_pg(owner_url, database, destination, restore=False)


def _restore(owner_url: object, database: str, source: Path) -> None:
    _run_pg(owner_url, database, source, restore=True)


def _run_pg(owner_url: object, database: str, dump_path: Path, *, restore: bool) -> None:
    del owner_url
    host = "127.0.0.1"
    port = "5432"
    tool = "pg_restore" if restore else "pg_dump"
    if shutil.which(tool):
        env = os.environ.copy()
        env["PGPASSWORD"] = "postgres"
        if restore:
            subprocess.run(
                [
                    "pg_restore",
                    "--no-owner",
                    "--role=boagent_owner",
                    "--exit-on-error",
                    "-h",
                    host,
                    "-p",
                    port,
                    "-U",
                    "postgres",
                    "-d",
                    database,
                    str(dump_path),
                ],
                check=True,
                env=env,
                cwd=REPO_ROOT,
            )
            return
        subprocess.run(
            ["pg_dump", "-Fc", "-h", host, "-p", port, "-U", "postgres", "-d", database, "-f", str(dump_path)],
            check=True,
            env=env,
            cwd=REPO_ROOT,
        )
        return
    base = ["docker", "compose", "exec", "-T", "-e", "PGPASSWORD=postgres", "postgres"]
    if restore:
        subprocess.run(
            [
                *base,
                "pg_restore",
                "--no-owner",
                "--role=boagent_owner",
                "--exit-on-error",
                "-U",
                "postgres",
                "-d",
                database,
            ],
            check=True,
            cwd=REPO_ROOT,
            stdin=dump_path.open("rb"),
        )
        return
    with dump_path.open("wb") as handle:
        subprocess.run(
            [*base, "pg_dump", "-Fc", "-U", "postgres", "-d", database],
            check=True,
            cwd=REPO_ROOT,
            stdout=handle,
        )


def _check_name(name: str) -> None:
    if name not in DATABASES:
        raise AssertionError(name)
