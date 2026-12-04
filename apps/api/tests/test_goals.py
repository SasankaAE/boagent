from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import AppSession, get_engine
from app.goals import goal_progress
from app.main import app, install_test_jwks
from app.models import User
from tests.conftest import settings_for_tests
from tests.jwt_keys import public_jwk, sign


def client(monkeypatch: object) -> TestClient:
    install_test_jwks([public_jwk()])
    monkeypatch.setattr("app.main.get_settings", settings_for_tests)  # type: ignore[attr-defined]

    def confirm(token: str, settings: object, *, expected_user_id: object) -> str:
        del token, settings, expected_user_id
        return "goals@example.com"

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


def test_goal_progress_allows_saved_above_the_target() -> None:
    assert goal_progress(0, 10_000) == (0, 10_000, 0)
    assert goal_progress(3_333, 10_000) == (3_333, 6_667, 0)
    assert goal_progress(10_000, 10_000) == (10_000, 0, 0)
    assert goal_progress(15_000, 10_000) == (15_000, 0, 5_000)


def test_goal_crud_archive_progress_and_currency_lock(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    user_id = uuid4()
    api = client(monkeypatch)
    headers = auth(user_id)
    assert api.patch("/api/v1/me", headers=headers, json={"currency_code": "USD", "timezone": "UTC"}).status_code == 200
    mismatch = api.post(
        "/api/v1/goals",
        headers=headers,
        json={"name": "House", "target_amount_minor": 10_000, "currency_code": "LKR"},
    )
    assert mismatch.status_code == 422
    assert mismatch.json()["code"] == "currency_mismatch"

    created = api.post(
        "/api/v1/goals",
        headers=headers,
        json={"name": " House ", "target_amount_minor": 10_000, "saved_amount_minor": 15_000, "target_date": "2027-01-01"},
    )
    assert created.status_code == 200
    body = created.json()
    assert body["name"] == "House"
    assert body["currency_code"] == "USD"
    assert body["progress_bps"] == 15_000
    assert body["remaining_minor"] == 0
    assert body["above_target_minor"] == 5_000
    assert body["archived"] is False

    locked = api.patch("/api/v1/me", headers=headers, json={"currency_code": "LKR"})
    assert locked.status_code == 409
    assert locked.json()["code"] == "currency_locked"

    edited = api.patch(
        f"/api/v1/goals/{body['id']}",
        headers=headers,
        json={"name": "Emergency", "saved_amount_minor": 2_500, "target_date": None},
    )
    assert edited.status_code == 200
    assert edited.json()["name"] == "Emergency"
    assert edited.json()["saved_amount_minor"] == 2_500
    assert edited.json()["progress_bps"] == 2_500
    assert edited.json()["remaining_minor"] == 7_500
    assert edited.json()["target_date"] is None

    dashboard = api.get("/api/v1/dashboard?year=2026&month=12", headers=headers).json()
    assert dashboard["goals"][0]["name"] == "Emergency"
    assert dashboard["goals"][0]["progress_bps"] == 2_500

    archived = api.post(f"/api/v1/goals/{body['id']}/archive", headers=headers)
    assert archived.status_code == 200
    assert archived.json()["archived"] is True
    assert api.get("/api/v1/goals", headers=headers).json()["goals"] == []
    listed = api.get("/api/v1/goals?include_archived=true", headers=headers).json()["goals"]
    assert listed[0]["archived"] is True
    assert api.get("/api/v1/dashboard?year=2026&month=12", headers=headers).json()["goals"] == []
    delete_user(user_id)


def test_user_cannot_read_or_change_another_users_goals(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    owner = uuid4()
    other = uuid4()
    api = client(monkeypatch)
    owner_headers = auth(owner)
    other_headers = auth(other)
    api.patch("/api/v1/me", headers=owner_headers, json={"currency_code": "USD", "timezone": "UTC"})
    api.patch("/api/v1/me", headers=other_headers, json={"currency_code": "USD", "timezone": "UTC"})
    secret = api.post(
        "/api/v1/goals",
        headers=other_headers,
        json={"name": "Secret", "target_amount_minor": 50_000, "saved_amount_minor": 1},
    )
    assert secret.status_code == 200
    secret_id = secret.json()["id"]
    visible = api.get("/api/v1/goals?include_archived=true", headers=owner_headers).json()
    assert visible["goals"] == []
    assert "Secret" not in str(visible)
    edited = api.patch(f"/api/v1/goals/{secret_id}", headers=owner_headers, json={"name": "Stolen"})
    assert edited.status_code == 404
    archived = api.post(f"/api/v1/goals/{secret_id}/archive", headers=owner_headers)
    assert archived.status_code == 404
    still = api.get("/api/v1/goals", headers=other_headers).json()["goals"]
    assert still[0]["name"] == "Secret"
    assert still[0]["archived"] is False
    delete_user(owner)
    delete_user(other)


def test_report_names_the_oldest_active_goal(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    monkeypatch.setattr("app.reports.clock", lambda: datetime(2026, 4, 15, tzinfo=UTC))
    user_id = uuid4()
    api = client(monkeypatch)
    headers = auth(user_id)
    assert api.patch("/api/v1/me", headers=headers, json={"currency_code": "USD", "timezone": "UTC"}).status_code == 200
    session = AppSession(bind=get_engine())
    session.info["admin_request"] = True
    session.execute(text("select admin_set_plan(cast(:target as uuid), 'pro')"), {"target": user_id})
    session.commit()
    session.close()
    older = api.post(
        "/api/v1/goals",
        headers=headers,
        json={"name": "Older", "target_amount_minor": 3_000},
    )
    newer = api.post(
        "/api/v1/goals",
        headers=headers,
        json={"name": "Newer", "target_amount_minor": 9_000},
    )
    assert older.status_code == 200
    assert newer.status_code == 200
    categories = api.get("/api/v1/categories", headers=headers).json()["categories"]
    housing = next(item["id"] for item in categories if item["name"] == "Housing")
    salary = next(item["id"] for item in categories if item["name"] == "Salary")
    assert api.put(
        "/api/v1/budgets",
        headers=headers,
        json={"category_id": housing, "year": 2026, "month": 3, "amount_minor": 10_000},
    ).status_code == 200
    assert api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": salary, "kind": "income", "amount_minor": 100_000, "occurred_on": "2026-03-01"},
    ).status_code == 200
    report = api.get("/api/v1/reports/2026/3", headers=headers).json()
    surplus = next(item for item in report["recommendations"] if item["rule_id"] == "reallocatable_surplus")
    assert "Older" in surplus["explanation"]
    assert "Newer" not in surplus["explanation"]
    assert surplus["explanation"].startswith("Next month, move USD 100.00 from Housing toward Older.")
    delete_user(user_id)
