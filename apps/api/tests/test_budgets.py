from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db import AppSession, get_engine
from app.main import app, install_test_jwks
from app.models import User
from app.profile import provision_if_absent
from tests.conftest import settings_for_tests
from tests.jwt_keys import public_jwk, sign


def client(monkeypatch: object) -> TestClient:
    install_test_jwks([public_jwk()])
    monkeypatch.setattr("app.main.get_settings", settings_for_tests)  # type: ignore[attr-defined]

    def confirm(token: str, settings: object, *, expected_user_id: object) -> str:
        del token, settings, expected_user_id
        return "budgets@example.com"

    monkeypatch.setattr("app.main.fetch_confirmed_email", confirm)  # type: ignore[attr-defined]
    return TestClient(app)


def auth(user_id: object) -> dict[str, str]:
    return {"Authorization": f"Bearer {sign(subject=user_id)}"}  # type: ignore[arg-type]


def delete_user(user_id: object) -> None:
    session = AppSession(bind=get_engine())
    session.info["user_id"] = str(user_id)
    row = session.get(User, user_id)
    if row is not None:
        session.delete(row)
        session.commit()
    session.close()


def test_budget_upsert_shows_spent_and_locks_currency(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    user_id = uuid4()
    api = client(monkeypatch)
    headers = auth(user_id)
    assert api.patch("/api/v1/me", headers=headers, json={"currency_code": "USD", "timezone": "UTC"}).status_code == 200
    categories = api.get("/api/v1/categories", headers=headers).json()["categories"]
    food = next(item for item in categories if item["name"] == "Food")
    salary = next(item for item in categories if item["name"] == "Salary")

    income = api.put(
        "/api/v1/budgets",
        headers=headers,
        json={"category_id": salary["id"], "year": 2026, "month": 12, "amount_minor": 1000, "currency_code": "USD"},
    )
    assert income.status_code == 422
    assert income.json()["code"] == "kind_mismatch"

    saved = api.put(
        "/api/v1/budgets",
        headers=headers,
        json={"category_id": food["id"], "year": 2026, "month": 12, "amount_minor": 0, "currency_code": "USD"},
    )
    assert saved.status_code == 200
    assert saved.json()["budget_amount_minor"] == 0

    locked = api.patch("/api/v1/me", headers=headers, json={"currency_code": "LKR"})
    assert locked.status_code == 409
    assert locked.json()["code"] == "currency_locked"

    posted = api.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "category_id": food["id"],
            "kind": "expense",
            "amount_minor": 2500,
            "occurred_on": "2026-12-04",
            "currency_code": "USD",
        },
    )
    assert posted.status_code == 200

    listed = api.get("/api/v1/budgets?year=2026&month=12", headers=headers)
    food_row = next(item for item in listed.json()["items"] if item["category_id"] == food["id"])
    assert food_row["budget_amount_minor"] == 0
    assert food_row["spent_minor"] == 2500
    housing = next(item for item in listed.json()["items"] if item["category_name"] == "Housing")
    assert housing["budget_amount_minor"] is None
    assert all(item["category_name"] != "Salary" for item in listed.json()["items"])

    updated = api.put(
        "/api/v1/budgets",
        headers=headers,
        json={"category_id": food["id"], "year": 2026, "month": 12, "amount_minor": 4000},
    )
    assert updated.json()["budget_amount_minor"] == 4000
    assert updated.json()["spent_minor"] == 2500

    mismatch = api.put(
        "/api/v1/budgets",
        headers=headers,
        json={"category_id": food["id"], "year": 2026, "month": 12, "amount_minor": 100, "currency_code": "LKR"},
    )
    assert mismatch.status_code == 422
    assert mismatch.json()["code"] == "currency_mismatch"

    removed = api.delete(f"/api/v1/budgets?category_id={food['id']}&year=2026&month=12", headers=headers)
    assert removed.status_code == 204
    after = api.get("/api/v1/budgets?year=2026&month=12", headers=headers)
    food_after = next(item for item in after.json()["items"] if item["category_id"] == food["id"])
    assert food_after["budget_amount_minor"] is None
    assert food_after["spent_minor"] == 2500
    delete_user(user_id)


def test_float_budget_amount_is_rejected(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    user_id = uuid4()
    api = client(monkeypatch)
    headers = auth(user_id)
    api.patch("/api/v1/me", headers=headers, json={"currency_code": "LKR"})
    categories = api.get("/api/v1/categories", headers=headers).json()["categories"]
    food = next(item for item in categories if item["name"] == "Food")
    response = api.put(
        "/api/v1/budgets",
        headers=headers,
        json={"category_id": food["id"], "year": 2026, "month": 12, "amount_minor": 1.5},
    )
    assert response.status_code == 422
    delete_user(user_id)


def test_user_cannot_read_or_change_another_users_budget(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    user_a = uuid4()
    user_b = uuid4()
    api = client(monkeypatch)
    headers_a = auth(user_a)
    headers_b = auth(user_b)
    api.patch("/api/v1/me", headers=headers_a, json={"currency_code": "USD"})
    api.patch("/api/v1/me", headers=headers_b, json={"currency_code": "USD"})
    food_b = next(
        item
        for item in api.get("/api/v1/categories", headers=headers_b).json()["categories"]
        if item["name"] == "Food"
    )
    saved = api.put(
        "/api/v1/budgets",
        headers=headers_b,
        json={"category_id": food_b["id"], "year": 2026, "month": 12, "amount_minor": 9000},
    )
    assert saved.status_code == 200

    visible = api.get("/api/v1/budgets?year=2026&month=12", headers=headers_a).json()["items"]
    assert all(item["budget_amount_minor"] != 9000 for item in visible)
    stolen = api.put(
        "/api/v1/budgets",
        headers=headers_a,
        json={"category_id": food_b["id"], "year": 2026, "month": 12, "amount_minor": 1},
    )
    assert stolen.status_code == 404
    still = api.get("/api/v1/budgets?year=2026&month=12", headers=headers_b).json()["items"]
    food = next(item for item in still if item["category_id"] == food_b["id"])
    assert food["budget_amount_minor"] == 9000
    denied = api.delete(
        f"/api/v1/budgets?category_id={food_b['id']}&year=2026&month=12",
        headers=headers_a,
    )
    assert denied.status_code == 404
    kept = api.get("/api/v1/budgets?year=2026&month=12", headers=headers_b).json()["items"]
    assert next(item for item in kept if item["category_id"] == food_b["id"])["budget_amount_minor"] == 9000
    delete_user(user_a)
    delete_user(user_b)


def test_expense_only_budget_foreign_key_and_cross_user_rows(app_engine: object) -> None:
    engine = app_engine
    user_a = uuid4()
    user_b = uuid4()
    owner = AppSession(bind=engine)  # type: ignore[arg-type]
    owner.info["user_id"] = str(user_a)
    provision_if_absent(owner, user_a, "a@example.com")
    owner.execute(text("update users set currency_code = 'USD' where id = :id"), {"id": user_a})
    expense_id = int(owner.scalar(text("select id from categories where name = 'Food'")))
    income_id = int(owner.scalar(text("select id from categories where name = 'Salary'")))
    owner.execute(
        text(
            """
            insert into budgets (user_id, category_id, kind, currency_code, year, month, amount_minor)
            values (:user_id, :category_id, 'expense', 'USD', 2026, 12, 100)
            """
        ),
        {"user_id": user_a, "category_id": expense_id},
    )
    owner.commit()
    with pytest.raises(DBAPIError):
        owner.execute(
            text(
                """
                insert into budgets (user_id, category_id, kind, currency_code, year, month, amount_minor)
                values (:user_id, :category_id, 'income', 'USD', 2026, 11, 100)
                """
            ),
            {"user_id": user_a, "category_id": expense_id},
        )
        owner.commit()
    owner.rollback()
    with pytest.raises(DBAPIError):
        owner.execute(
            text(
                """
                insert into budgets (user_id, category_id, kind, currency_code, year, month, amount_minor)
                values (:user_id, :category_id, 'expense', 'USD', 2026, 11, 100)
                """
            ),
            {"user_id": user_a, "category_id": income_id},
        )
        owner.commit()
    owner.rollback()
    owner.close()

    other = AppSession(bind=engine)  # type: ignore[arg-type]
    other.info["user_id"] = str(user_b)
    provision_if_absent(other, user_b, "b@example.com")
    other.commit()
    assert other.scalar(text("select count(*) from budgets where user_id = :id"), {"id": user_a}) == 0
    assert other.execute(
        text("update budgets set amount_minor = 5 where user_id = :id"),
        {"id": user_a},
    ).rowcount == 0
    with pytest.raises(DBAPIError):
        other.execute(
            text(
                """
                insert into budgets (user_id, category_id, kind, currency_code, year, month, amount_minor)
                values (:user_id, :category_id, 'expense', 'USD', 2026, 12, 100)
                """
            ),
            {"user_id": user_b, "category_id": expense_id},
        )
        other.commit()
    other.rollback()
    other.close()

    cleanup = AppSession(bind=engine)  # type: ignore[arg-type]
    cleanup.info["user_id"] = str(user_a)
    row = cleanup.get(User, user_a)
    assert row is not None
    cleanup.delete(row)
    cleanup.commit()
    cleanup.close()
    other_cleanup = AppSession(bind=engine)  # type: ignore[arg-type]
    other_cleanup.info["user_id"] = str(user_b)
    other_row = other_cleanup.get(User, user_b)
    assert other_row is not None
    other_cleanup.delete(other_row)
    other_cleanup.commit()
    other_cleanup.close()
