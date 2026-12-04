from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine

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
        return "reports@example.com"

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


def set_plan(owner_engine: Engine, user_id: object, plan: str) -> None:
    session = AppSession(bind=owner_engine)
    session.info["user_id"] = str(user_id)
    session.info["admin_request"] = True
    result = session.execute(text("update users set plan = :plan where id = :id"), {"plan": plan, "id": user_id})
    assert result.rowcount == 1  # type: ignore[attr-defined]
    session.commit()
    session.close()


def category_id(api: TestClient, headers: dict[str, str], name: str) -> int:
    categories = api.get("/api/v1/categories", headers=headers).json()["categories"]
    return int(next(item["id"] for item in categories if item["name"] == name))


def test_free_and_pro_lists_and_timezone_clock(monkeypatch: object, app_engine: object, owner_engine: Engine) -> None:
    del app_engine
    monkeypatch.setattr("app.reports.clock", lambda: datetime(2026, 3, 31, 19, 0, tzinfo=UTC))
    monkeypatch.setattr("app.entitlements.clock", lambda: datetime(2026, 3, 31, 19, 0, tzinfo=UTC))
    user_id = uuid4()
    api = client(monkeypatch)
    headers = auth(user_id)
    assert api.patch(
        "/api/v1/me",
        headers=headers,
        json={"currency_code": "USD", "timezone": "UTC", "savings_target_percent": 20},
    ).status_code == 200
    food = category_id(api, headers, "Food")
    transport = category_id(api, headers, "Transport")
    assert api.put(
        "/api/v1/budgets",
        headers=headers,
        json={"category_id": food, "year": 2026, "month": 3, "amount_minor": 100},
    ).status_code == 200
    assert api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": food, "kind": "expense", "amount_minor": 400, "occurred_on": "2026-03-02"},
    ).status_code == 200
    assert api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": transport, "kind": "expense", "amount_minor": 30, "occurred_on": "2026-03-03"},
    ).status_code == 200
    assert api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": category_id(api, headers, "Salary"), "kind": "income", "amount_minor": 100, "occurred_on": "2026-03-01"},
    ).status_code == 200

    pace = api.get("/api/v1/reports/2026/3", headers=headers).json()
    assert pace["status"] == "in_progress"
    assert [item["rule_id"] for item in pace["recommendations"]] == ["deficit_pace"]
    assert pace["recommendations_omitted"] > 0

    assert api.patch("/api/v1/me", headers=headers, json={"timezone": "Asia/Colombo"}).status_code == 200
    completed = api.get("/api/v1/reports/2026/3", headers=headers).json()
    assert completed["status"] == "completed"
    assert completed["recommendations"][0]["rule_id"] == "deficit"
    assert completed["recommendations_omitted"] >= 1
    free_dashboard = api.get("/api/v1/dashboard?year=2026&month=3&all=true", headers=headers).json()
    free_report = api.get("/api/v1/reports/2026/3?all=true", headers=headers).json()
    assert [item["rule_id"] for item in free_dashboard["recommendations"]] == ["deficit"]
    assert [item["rule_id"] for item in free_report["recommendations"]] == ["deficit"]
    assert free_dashboard["recommendations_omitted"] == completed["recommendations_omitted"]
    assert free_report["recommendations_omitted"] == completed["recommendations_omitted"]
    food_line = next(item for item in free_report["categories"] if item["name"] == "Food")
    assert food_line["amount_minor"] == 400
    assert food_line["budget_minor"] == 100

    set_plan(owner_engine, user_id, "pro")
    pro_report = api.get("/api/v1/reports/2026/3", headers=headers).json()
    pro_dashboard = api.get("/api/v1/dashboard?year=2026&month=3", headers=headers).json()
    assert pro_report["recommendations_omitted"] == 0
    assert pro_dashboard["recommendations_omitted"] == 0
    assert len(pro_report["recommendations"]) > 1
    assert [item["rule_id"] for item in pro_report["recommendations"]] == [
        item["rule_id"] for item in pro_dashboard["recommendations"]
    ]
    assert "deficit_pace" not in [item["rule_id"] for item in pro_report["recommendations"]]

    future = api.get("/api/v1/reports/2026/5", headers=headers).json()
    assert future["status"] == "future"
    assert future["recommendations"] == []
    assert future["recommendations_omitted"] == 0
    delete_user(user_id)


def test_report_excludes_the_other_user(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    monkeypatch.setattr("app.reports.clock", lambda: datetime(2026, 6, 15, tzinfo=UTC))
    monkeypatch.setattr("app.entitlements.clock", lambda: datetime(2026, 6, 15, tzinfo=UTC))
    user_a = uuid4()
    user_b = uuid4()
    api = client(monkeypatch)
    headers_a = auth(user_a)
    headers_b = auth(user_b)
    api.patch("/api/v1/me", headers=headers_a, json={"currency_code": "USD", "timezone": "UTC"})
    api.patch("/api/v1/me", headers=headers_b, json={"currency_code": "USD", "timezone": "UTC"})
    created = api.post(
        "/api/v1/categories",
        headers=headers_b,
        json={"name": "Secret", "kind": "expense", "is_discretionary": True},
    )
    assert created.status_code == 200
    assert api.post(
        "/api/v1/transactions",
        headers=headers_b,
        json={
            "category_id": created.json()["id"],
            "kind": "expense",
            "amount_minor": 50_000,
            "occurred_on": "2026-06-02",
        },
    ).status_code == 200
    assert api.post(
        "/api/v1/transactions",
        headers=headers_a,
        json={
            "category_id": category_id(api, headers_a, "Food"),
            "kind": "expense",
            "amount_minor": 200,
            "occurred_on": "2026-06-02",
        },
    ).status_code == 200
    report = api.get("/api/v1/reports/2026/6", headers=headers_a).json()
    assert report["expense_minor"] == 200
    assert "Secret" not in str(report)
    delete_user(user_a)
    delete_user(user_b)


def insert_goal(user_id: object, name: str, currency: str) -> None:
    session = AppSession(bind=get_engine())
    session.info["user_id"] = str(user_id)
    session.execute(
        text(
            """
            insert into savings_goals (user_id, name, currency_code, target_amount_minor, created_at)
            values (:user_id, :name, :currency, 3000, '2026-01-01T00:00:00Z')
            """
        ),
        {"user_id": user_id, "name": name, "currency": currency},
    )
    session.commit()
    session.close()


def test_single_rules_and_seeded_goal_stay_on_the_owner(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    monkeypatch.setattr("app.reports.clock", lambda: datetime(2026, 4, 15, tzinfo=UTC))
    monkeypatch.setattr("app.entitlements.clock", lambda: datetime(2026, 4, 15, tzinfo=UTC))
    owner = uuid4()
    other = uuid4()
    api = client(monkeypatch)
    headers = auth(owner)
    other_headers = auth(other)
    assert api.patch("/api/v1/me", headers=headers, json={"currency_code": "LKR", "timezone": "UTC"}).status_code == 200
    assert api.patch("/api/v1/me", headers=other_headers, json={"currency_code": "USD", "timezone": "UTC"}).status_code == 200
    session = AppSession(bind=get_engine())
    session.info["admin_request"] = True
    session.execute(text("select admin_set_plan(cast(:target as uuid), 'pro')"), {"target": owner})
    session.commit()
    session.close()
    housing = category_id(api, headers, "Housing")
    assert api.put(
        "/api/v1/budgets",
        headers=headers,
        json={"category_id": housing, "year": 2026, "month": 3, "amount_minor": 666_666},
    ).status_code == 200
    assert api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": housing, "kind": "expense", "amount_minor": 566_666, "occurred_on": "2026-03-10"},
    ).status_code == 200
    assert api.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "category_id": category_id(api, headers, "Salary"),
            "kind": "income",
            "amount_minor": 10_000_000,
            "occurred_on": "2026-03-01",
        },
    ).status_code == 200
    insert_goal(owner, "Rainy day", "LKR")
    insert_goal(other, "Hidden goal", "USD")
    surplus = api.get("/api/v1/reports/2026/3", headers=headers).json()
    assert [item["rule_id"] for item in surplus["recommendations"]] == ["reallocatable_surplus"]
    assert "Rainy day" in surplus["recommendations"][0]["explanation"]
    assert "Hidden goal" not in str(surplus)
    assert surplus["recommendations_omitted"] == 0

    pace_user = uuid4()
    pace_headers = auth(pace_user)
    assert api.patch("/api/v1/me", headers=pace_headers, json={"currency_code": "USD", "timezone": "UTC"}).status_code == 200
    food = category_id(api, pace_headers, "Food")
    assert api.put(
        "/api/v1/budgets",
        headers=pace_headers,
        json={"category_id": food, "year": 2026, "month": 4, "amount_minor": 1_000},
    ).status_code == 200
    assert api.post(
        "/api/v1/transactions",
        headers=pace_headers,
        json={"category_id": food, "kind": "expense", "amount_minor": 900, "occurred_on": "2026-04-02"},
    ).status_code == 200
    assert api.post(
        "/api/v1/transactions",
        headers=pace_headers,
        json={
            "category_id": category_id(api, pace_headers, "Salary"),
            "kind": "income",
            "amount_minor": 1_000,
            "occurred_on": "2026-04-01",
        },
    ).status_code == 200
    for path in ("/api/v1/reports/2026/4?all=true", "/api/v1/dashboard?year=2026&month=4&all=true"):
        body = api.get(path, headers=pace_headers).json()
        assert [item["rule_id"] for item in body["recommendations"]] == ["savings_rate_pace"]
        assert body["recommendations_omitted"] == 0

    empty_user = uuid4()
    empty_headers = auth(empty_user)
    assert api.patch("/api/v1/me", headers=empty_headers, json={"currency_code": "USD", "timezone": "UTC"}).status_code == 200
    for path in ("/api/v1/reports/2026/3", "/api/v1/dashboard?year=2026&month=3"):
        body = api.get(path, headers=empty_headers).json()
        assert body["recommendations"] == []
        assert body["recommendations_omitted"] == 0
    delete_user(owner)
    delete_user(other)
    delete_user(pace_user)
    delete_user(empty_user)
