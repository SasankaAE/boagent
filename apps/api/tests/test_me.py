from datetime import date
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.db import AppSession, get_engine
from app.main import app, install_test_jwks
from app.models import Budget, SavingsGoal, Transaction, User
from tests.conftest import settings_for_tests
from tests.jwt_keys import public_jwk, sign


def client(monkeypatch: object) -> TestClient:
    install_test_jwks([public_jwk()])
    monkeypatch.setattr("app.main.get_settings", settings_for_tests)  # type: ignore[attr-defined]
    return TestClient(app)


def test_unverified_email_does_not_create_a_user(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    user_id = uuid4()

    class Unconfirmed:
        status_code = 200

        def json(self) -> dict[str, object]:
            return {"id": str(user_id), "email": "person@example.com", "email_confirmed_at": None}

    def get_user(*_args: object, **_kwargs: object) -> Unconfirmed:
        return Unconfirmed()

    monkeypatch.setattr("app.auth.httpx.get", get_user)
    response = client(monkeypatch).get(
        "/api/v1/me",
        headers={"Authorization": f"Bearer {sign(subject=user_id)}"},
    )
    assert response.status_code == 403
    assert response.json()["code"] == "email_unverified"
    session = AppSession(bind=get_engine())
    session.info["user_id"] = str(user_id)
    assert session.get(User, user_id) is None
    session.close()


def test_profile_provision_patch_and_currency_lock(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    user_id = uuid4()
    calls = {"count": 0}

    def confirm(token: str, settings: object, *, expected_user_id: object) -> str:
        del token, settings
        calls["count"] += 1
        assert expected_user_id == user_id
        return "person@example.com"

    monkeypatch.setattr("app.main.fetch_confirmed_email", confirm)  # type: ignore[attr-defined]
    api = client(monkeypatch)
    headers = {"Authorization": f"Bearer {sign(subject=user_id)}"}
    created = api.get("/api/v1/me", headers=headers)
    assert created.status_code == 200
    body = created.json()
    assert body["email"] == "person@example.com"
    assert body["currency_code"] is None
    assert body["plan"] == "free"
    assert body["currency_locked"] is False
    assert body["timezone"] == "UTC"

    again = api.get("/api/v1/me", headers=headers)
    assert again.status_code == 200
    assert calls["count"] == 1

    missing_user = api.patch(
        "/api/v1/me",
        headers=headers,
        json={"timezone": "Not/AZone"},
    )
    assert missing_user.status_code == 422
    assert missing_user.json()["code"] == "invalid_timezone"

    rejected = api.patch("/api/v1/me", headers=headers, json={"user_id": str(uuid4())})
    assert rejected.status_code == 422

    patched = api.patch(
        "/api/v1/me",
        headers=headers,
        json={
            "display_name": "Asha",
            "timezone": "Asia/Colombo",
            "currency_code": "LKR",
            "savings_target_percent": 25,
        },
    )
    assert patched.status_code == 200
    assert patched.json()["currency_code"] == "LKR"
    assert patched.json()["display_name"] == "Asha"
    assert patched.json()["savings_target_percent"] == 25

    session = AppSession(bind=get_engine())
    session.info["user_id"] = str(user_id)
    category_id = session.scalar(text("select id from categories where kind = 'expense' limit 1"))
    session.add(
        Transaction(
            user_id=user_id,
            category_id=int(category_id),
            kind="expense",
            amount_minor=100,
            currency_code="LKR",
            occurred_on=date(2026, 12, 1),
            note="",
        )
    )
    session.commit()
    session.close()

    locked = api.get("/api/v1/me", headers=headers)
    assert locked.json()["currency_locked"] is True
    change = api.patch("/api/v1/me", headers=headers, json={"currency_code": "USD"})
    assert change.status_code == 409
    assert change.json()["code"] == "currency_locked"
    same = api.patch("/api/v1/me", headers=headers, json={"currency_code": "LKR"})
    assert same.status_code == 200

    cleanup = AppSession(bind=get_engine())
    cleanup.info["user_id"] = str(user_id)
    row = cleanup.get(User, user_id)
    assert row is not None
    cleanup.delete(row)
    cleanup.commit()
    cleanup.close()


def test_budget_and_goal_also_lock_currency(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    user_id = uuid4()

    def confirm(token: str, settings: object, *, expected_user_id: object) -> str:
        del token, settings, expected_user_id
        return "goal@example.com"

    monkeypatch.setattr("app.main.fetch_confirmed_email", confirm)  # type: ignore[attr-defined]
    api = client(monkeypatch)
    headers = {"Authorization": f"Bearer {sign(subject=user_id)}"}
    assert api.patch("/api/v1/me", headers=headers, json={"currency_code": "USD"}).status_code == 200
    session = AppSession(bind=get_engine())
    session.info["user_id"] = str(user_id)
    session.add(
        SavingsGoal(
            user_id=user_id,
            name="Rainy day",
            currency_code="USD",
            target_amount_minor=1000,
            saved_amount_minor=0,
        )
    )
    session.commit()
    change = api.patch("/api/v1/me", headers=headers, json={"currency_code": "LKR"})
    assert change.status_code == 409
    goal = session.scalars(select(SavingsGoal)).one()
    session.delete(goal)
    session.commit()
    category_id = session.scalar(text("select id from categories where kind = 'expense' limit 1"))
    session.add(
        Budget(
            user_id=user_id,
            category_id=int(category_id),
            kind="expense",
            currency_code="USD",
            year=2026,
            month=12,
            amount_minor=0,
        )
    )
    session.commit()
    change = api.patch("/api/v1/me", headers=headers, json={"currency_code": "LKR"})
    assert change.status_code == 409
    row = session.get(User, user_id)
    assert row is not None
    session.delete(row)
    session.commit()
    session.close()
