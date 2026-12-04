from uuid import uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError

from app.db import AppSession
from app.models import Category, User
from app.profile import SEED_CATEGORIES, provision_if_absent
from tests.conftest import assert_not_superuser


def test_roles_are_not_superuser(owner_engine: Engine, app_engine: Engine) -> None:
    assert_not_superuser(owner_engine)
    assert_not_superuser(app_engine)


def test_pool_reuse_hides_the_previous_user(app_engine: Engine) -> None:
    user_a = uuid4()
    user_b = uuid4()
    first = AppSession(bind=app_engine)
    first.info["user_id"] = str(user_a)
    provision_if_absent(first, user_a, "a@example.com")
    first.commit()
    first_pid = first.scalar(text("select pg_backend_pid()"))
    first.close()

    second = AppSession(bind=app_engine)
    second.info["user_id"] = str(user_b)
    second_pid = second.scalar(text("select pg_backend_pid()"))
    visible = second.scalar(select(func.count()).select_from(User))
    second.commit()
    second.close()

    third = AppSession(bind=app_engine)
    third_pid = third.scalar(text("select pg_backend_pid()"))
    setting = third.scalar(text("select current_setting('app.user_id', true)"))
    unscoped = third.scalar(select(func.count()).select_from(User))
    third.commit()
    third.close()

    assert first_pid == second_pid == third_pid
    assert visible == 0
    assert unscoped == 0
    assert setting == ""

    cleanup = AppSession(bind=app_engine)
    cleanup.info["user_id"] = str(user_a)
    row = cleanup.get(User, user_a)
    if row is not None:
        cleanup.delete(row)
    cleanup.commit()
    cleanup.close()


def test_session_level_user_is_cleared_on_the_next_transaction(app_engine: Engine) -> None:
    user_a = uuid4()
    setup = AppSession(bind=app_engine)
    setup.info["user_id"] = str(user_a)
    provision_if_absent(setup, user_a, "leftover@example.com")
    setup.commit()
    setup.close()

    with app_engine.connect() as connection:
        connection.execute(text("select set_config('app.user_id', :value, false)"), {"value": str(user_a)})
        connection.commit()

    follow = AppSession(bind=app_engine)
    setting = follow.scalar(text("select current_setting('app.user_id', true)"))
    visible = follow.scalar(select(func.count()).select_from(User))
    follow.commit()
    follow.close()
    assert setting == ""
    assert visible == 0

    cleanup = AppSession(bind=app_engine)
    cleanup.info["user_id"] = str(user_a)
    row = cleanup.get(User, user_a)
    if row is not None:
        cleanup.delete(row)
    cleanup.commit()
    cleanup.close()


def test_rls_is_enabled_and_forced(owner_engine: Engine) -> None:
    names = ("users", "categories", "transactions", "budgets", "savings_goals")
    with owner_engine.connect() as connection:
        rows = connection.execute(
            text(
                """
                select relname, relrowsecurity, relforcerowsecurity
                from pg_class
                where relkind = 'r' and relname = any(:names)
                """
            ),
            {"names": list(names)},
        ).all()
    found = {row.relname: (row.relrowsecurity, row.relforcerowsecurity) for row in rows}
    assert set(found) == set(names)
    assert all(flags == (True, True) for flags in found.values())


def test_user_cannot_select_insert_update_or_delete_another_users_rows(app_engine: Engine) -> None:
    owner = uuid4()
    other = uuid4()
    setup = AppSession(bind=app_engine)
    setup.info["user_id"] = str(other)
    provision_if_absent(setup, other, "other@example.com")
    category_id = int(setup.scalar(text("select id from categories where kind = 'expense' limit 1")))
    setup.execute(
        text(
            """
            insert into transactions
              (user_id, category_id, kind, amount_minor, currency_code, occurred_on)
            values (:user_id, :category_id, 'expense', 100, 'USD', '2026-12-01')
            """
        ),
        {"user_id": other, "category_id": category_id},
    )
    setup.execute(
        text(
            """
            insert into budgets
              (user_id, category_id, kind, currency_code, year, month, amount_minor)
            values (:user_id, :category_id, 'expense', 'USD', 2026, 12, 0)
            """
        ),
        {"user_id": other, "category_id": category_id},
    )
    setup.execute(
        text(
            """
            insert into savings_goals
              (user_id, name, currency_code, target_amount_minor)
            values (:user_id, 'Other goal', 'USD', 1000)
            """
        ),
        {"user_id": other},
    )
    setup.commit()
    setup.close()

    attacker = AppSession(bind=app_engine)
    attacker.info["user_id"] = str(owner)
    for table in ("users", "categories", "transactions", "budgets", "savings_goals"):
        column = "id" if table == "users" else "user_id"
        visible = attacker.scalar(
            text(f"select count(*) from {table} where {column} = :user_id"),
            {"user_id": other},
        )
        assert visible == 0
    stranger = uuid4()
    with pytest.raises(DBAPIError):
        attacker.execute(
            text("insert into users (id, email) values (:id, 'stolen@example.com')"),
            {"id": stranger},
        )
        attacker.commit()
    attacker.rollback()
    for statement in (
        "update users set display_name = 'stolen' where id = :user_id",
        "delete from users where id = :user_id",
        "update categories set name = 'stolen' where user_id = :user_id",
        "delete from categories where user_id = :user_id",
        "update transactions set note = 'stolen' where user_id = :user_id",
        "delete from transactions where user_id = :user_id",
        "update budgets set amount_minor = 1 where user_id = :user_id",
        "delete from budgets where user_id = :user_id",
        "update savings_goals set name = 'stolen' where user_id = :user_id",
        "delete from savings_goals where user_id = :user_id",
    ):
        result = attacker.execute(text(statement), {"user_id": other})
        assert result.rowcount == 0
    with pytest.raises(DBAPIError):
        attacker.execute(
            text(
                """
                insert into categories (user_id, name, kind, is_discretionary)
                values (:user_id, 'Stolen', 'expense', false)
                """
            ),
            {"user_id": other},
        )
        attacker.commit()
    attacker.rollback()
    attacker.close()

    check = AppSession(bind=app_engine)
    check.info["user_id"] = str(other)
    assert check.get(User, other) is not None
    assert check.scalar(select(func.count()).select_from(Category)) == len(SEED_CATEGORIES)
    check.delete(check.get(User, other))
    check.commit()
    check.close()


def test_app_cannot_insert_pro_plan(app_engine: Engine) -> None:
    user_id = uuid4()
    session = AppSession(bind=app_engine)
    session.info["user_id"] = str(user_id)
    with pytest.raises(DBAPIError):
        session.execute(
            text("insert into users (id, email, plan) values (:id, 'pro@example.com', 'pro')"),
            {"id": user_id},
        )
        session.commit()
    session.rollback()
    assert session.get(User, user_id) is None
    session.close()


def test_app_role_cannot_change_plan_and_seeds_categories(app_engine: Engine) -> None:
    user_id = uuid4()
    session = AppSession(bind=app_engine)
    session.info["user_id"] = str(user_id)
    provision_if_absent(session, user_id, "seed@example.com")
    session.commit()
    names = {
        (row.name, row.kind, row.is_discretionary)
        for row in session.scalars(select(Category)).all()
    }
    assert names == set(SEED_CATEGORIES)
    with pytest.raises(DBAPIError):
        session.execute(text("update users set plan = 'pro' where id = :id"), {"id": user_id})
        session.commit()
    session.rollback()
    session.close()

    cleanup = AppSession(bind=app_engine)
    cleanup.info["user_id"] = str(user_id)
    row = cleanup.get(User, user_id)
    assert row is not None
    assert row.plan == "free"
    cleanup.delete(row)
    cleanup.commit()
    cleanup.close()
