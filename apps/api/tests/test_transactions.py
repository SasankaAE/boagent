from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db import AppSession, get_engine
from app.main import app, install_test_jwks
from app.models import User
from tests.conftest import settings_for_tests
from tests.jwt_keys import public_jwk, sign


def client(monkeypatch: object) -> TestClient:
    install_test_jwks([public_jwk()])
    monkeypatch.setattr("app.main.get_settings", settings_for_tests)  # type: ignore[attr-defined]

    def confirm(token: str, settings: object, *, expected_user_id: object) -> str:
        del token, settings, expected_user_id
        return "ledger@example.com"

    monkeypatch.setattr("app.main.fetch_confirmed_email", confirm)  # type: ignore[attr-defined]
    return TestClient(app)


def auth(user_id: object) -> dict[str, str]:
    return {"Authorization": f"Bearer {sign(subject=user_id)}"}  # type: ignore[arg-type]


def test_category_and_transaction_crud_locks_currency(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    user_id = uuid4()
    api = client(monkeypatch)
    headers = auth(user_id)
    assert api.patch("/api/v1/me", headers=headers, json={"currency_code": "LKR", "timezone": "Asia/Colombo"}).status_code == 200

    created = api.post(
        "/api/v1/categories",
        headers=headers,
        json={"name": "Cafe", "kind": "expense", "is_discretionary": True},
    )
    assert created.status_code == 200
    category_id = created.json()["id"]
    renamed = api.patch(
        f"/api/v1/categories/{category_id}",
        headers=headers,
        json={"name": "Coffee", "is_discretionary": False, "archived": False},
    )
    assert renamed.json()["name"] == "Coffee"
    assert renamed.json()["is_discretionary"] is False

    listed = api.get("/api/v1/categories", headers=headers)
    assert any(item["name"] == "Coffee" for item in listed.json()["categories"])

    posted = api.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "category_id": category_id,
            "kind": "expense",
            "amount_minor": 25000,
            "occurred_on": "2026-12-04",
            "note": "latte",
            "currency_code": "LKR",
        },
    )
    assert posted.status_code == 200
    transaction_id = posted.json()["id"]
    assert posted.json()["category_name"] == "Coffee"
    assert posted.json()["amount_minor"] == 25000

    month = api.get("/api/v1/transactions?year=2026&month=12", headers=headers)
    assert month.json()["total"] == 1
    other_month = api.get("/api/v1/transactions?year=2026&month=11", headers=headers)
    assert other_month.json()["total"] == 0
    by_category = api.get(f"/api/v1/transactions?year=2026&month=12&category_id={category_id}", headers=headers)
    assert by_category.json()["total"] == 1

    changed = api.patch(
        f"/api/v1/transactions/{transaction_id}",
        headers=headers,
        json={"amount_minor": 30000, "note": "second cup"},
    )
    assert changed.json()["amount_minor"] == 30000

    mismatch = api.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "category_id": category_id,
            "kind": "income",
            "amount_minor": 100,
            "occurred_on": "2026-12-05",
            "currency_code": "USD",
        },
    )
    assert mismatch.status_code == 422
    assert mismatch.json()["code"] == "currency_mismatch"

    locked = api.patch("/api/v1/me", headers=headers, json={"currency_code": "USD"})
    assert locked.status_code == 409
    assert locked.json()["code"] == "currency_locked"

    assert api.delete(f"/api/v1/transactions/{transaction_id}", headers=headers).status_code == 204
    assert api.get("/api/v1/transactions?year=2026&month=12", headers=headers).json()["total"] == 0

    archived = api.patch(f"/api/v1/categories/{category_id}", headers=headers, json={"archived": True})
    assert archived.json()["archived_at"] is not None
    hidden = api.get("/api/v1/categories", headers=headers)
    assert all(item["id"] != category_id for item in hidden.json()["categories"])

    session = AppSession(bind=get_engine())
    session.info["user_id"] = str(user_id)
    row = session.get(User, user_id)
    assert row is not None
    session.delete(row)
    session.commit()
    session.close()


def test_float_amount_is_rejected(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    user_id = uuid4()
    api = client(monkeypatch)
    headers = auth(user_id)
    api.patch("/api/v1/me", headers=headers, json={"currency_code": "USD"})
    categories = api.get("/api/v1/categories", headers=headers).json()["categories"]
    food = next(item for item in categories if item["name"] == "Food")
    response = api.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "category_id": food["id"],
            "kind": "expense",
            "amount_minor": 1.5,
            "occurred_on": "2026-12-01",
        },
    )
    assert response.status_code == 422
    session = AppSession(bind=get_engine())
    session.info["user_id"] = str(user_id)
    row = session.get(User, user_id)
    assert row is not None
    session.delete(row)
    session.commit()
    session.close()


def test_composite_foreign_key_and_immutable_kind(app_engine: object) -> None:
    from app.profile import provision_if_absent

    engine = app_engine
    user_a = uuid4()
    user_b = uuid4()
    first = AppSession(bind=engine)  # type: ignore[arg-type]
    first.info["user_id"] = str(user_a)
    provision_if_absent(first, user_a, "a@example.com")
    category_id = int(first.scalar(text("select id from categories where name = 'Food'")))
    first.commit()
    first.close()
    second = AppSession(bind=engine)  # type: ignore[arg-type]
    second.info["user_id"] = str(user_b)
    provision_if_absent(second, user_b, "b@example.com")
    second.commit()
    with pytest.raises(DBAPIError):
        second.execute(
            text(
                """
                insert into transactions
                  (user_id, category_id, kind, amount_minor, currency_code, occurred_on)
                values (:user_id, :category_id, 'expense', 100, 'USD', '2026-12-01')
                """
            ),
            {"user_id": user_b, "category_id": category_id},
        )
        second.commit()
    second.rollback()
    second.close()

    owner = AppSession(bind=engine)  # type: ignore[arg-type]
    owner.info["user_id"] = str(user_a)
    with pytest.raises(DBAPIError):
        owner.execute(
            text(
                """
                insert into transactions
                  (user_id, category_id, kind, amount_minor, currency_code, occurred_on)
                values (:user_id, :category_id, 'income', 100, 'USD', '2026-12-01')
                """
            ),
            {"user_id": user_a, "category_id": category_id},
        )
        owner.commit()
    owner.rollback()
    with pytest.raises(DBAPIError):
        owner.execute(text("update categories set kind = 'income' where id = :id"), {"id": category_id})
        owner.commit()
    owner.rollback()
    row = owner.get(User, user_a)
    assert row is not None
    owner.delete(row)
    owner.commit()
    owner.close()
    cleanup = AppSession(bind=engine)  # type: ignore[arg-type]
    cleanup.info["user_id"] = str(user_b)
    other = cleanup.get(User, user_b)
    assert other is not None
    cleanup.delete(other)
    cleanup.commit()
    cleanup.close()
