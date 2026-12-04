from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text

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
        return "dashboard@example.com"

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


def set_plan(user_id: object, plan: str) -> None:
    session = AppSession(bind=get_engine())
    session.info["admin_request"] = True
    session.execute(
        text("select admin_set_plan(cast(:target as uuid), :plan)"),
        {"target": user_id, "plan": plan},
    )
    session.commit()
    session.close()


def category_id(api: TestClient, headers: dict[str, str], name: str) -> int:
    categories = api.get("/api/v1/categories", headers=headers).json()["categories"]
    return int(next(item["id"] for item in categories if item["name"] == name))


def post(api: TestClient, headers: dict[str, str], *, category: int, kind: str, amount: int, day: str) -> None:
    response = api.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "category_id": category,
            "kind": kind,
            "amount_minor": amount,
            "occurred_on": day,
        },
    )
    assert response.status_code == 200


def test_dashboard_locks_every_savings_rate_example(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    user_id = uuid4()
    api = client(monkeypatch)
    headers = auth(user_id)
    assert api.patch("/api/v1/me", headers=headers, json={"currency_code": "USD", "timezone": "UTC"}).status_code == 200
    set_plan(user_id, "pro")
    salary = category_id(api, headers, "Salary")
    food = category_id(api, headers, "Food")

    post(api, headers, category=food, kind="expense", amount=500, day="2026-01-15")
    january = api.get("/api/v1/dashboard?year=2026&month=1", headers=headers).json()
    assert january["income_minor"] == 0
    assert january["expense_minor"] == 500
    assert january["balance_minor"] == -500
    assert january["savings_rate_bps"] == 0

    post(api, headers, category=salary, kind="income", amount=300, day="2026-02-01")
    post(api, headers, category=food, kind="expense", amount=200, day="2026-02-28")
    february = api.get("/api/v1/dashboard?year=2026&month=2", headers=headers).json()
    assert february["income_minor"] == 300
    assert february["expense_minor"] == 200
    assert february["balance_minor"] == 100
    assert february["savings_rate_bps"] == 3333

    post(api, headers, category=salary, kind="income", amount=3, day="2026-03-01")
    post(api, headers, category=food, kind="expense", amount=4, day="2026-03-31")
    march = api.get("/api/v1/dashboard?year=2026&month=3", headers=headers).json()
    assert march["balance_minor"] == -1
    assert march["savings_rate_bps"] == -3333

    post(api, headers, category=salary, kind="income", amount=10_000, day="2026-04-01")
    post(api, headers, category=food, kind="expense", amount=20_000, day="2026-04-30")
    april = api.get("/api/v1/dashboard?year=2026&month=4", headers=headers).json()
    assert april["balance_minor"] == -10_000
    assert april["savings_rate_bps"] == -10_000

    empty = api.get("/api/v1/dashboard?year=2026&month=5", headers=headers).json()
    assert empty["year"] == 2026
    assert empty["month"] == 5
    assert empty["currency_code"] == "USD"
    assert empty["income_minor"] == 0
    assert empty["expense_minor"] == 0
    assert empty["balance_minor"] == 0
    assert empty["savings_rate_bps"] == 0

    post(api, headers, category=salary, kind="income", amount=100, day="2026-06-30")
    post(api, headers, category=salary, kind="income", amount=999, day="2026-07-01")
    june = api.get("/api/v1/dashboard?year=2026&month=6", headers=headers).json()
    july = api.get("/api/v1/dashboard?year=2026&month=7", headers=headers).json()
    assert june["income_minor"] == 100
    assert july["income_minor"] == 999
    delete_user(user_id)


def test_dashboard_excludes_the_other_user(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    user_a = uuid4()
    user_b = uuid4()
    api = client(monkeypatch)
    headers_a = auth(user_a)
    headers_b = auth(user_b)
    api.patch("/api/v1/me", headers=headers_a, json={"currency_code": "LKR"})
    api.patch("/api/v1/me", headers=headers_b, json={"currency_code": "USD"})
    salary_a = category_id(api, headers_a, "Salary")
    food_a = category_id(api, headers_a, "Food")
    salary_b = category_id(api, headers_b, "Salary")
    post(api, headers_a, category=salary_a, kind="income", amount=300, day="2026-12-01")
    post(api, headers_a, category=food_a, kind="expense", amount=200, day="2026-12-31")
    post(api, headers_b, category=salary_b, kind="income", amount=50_000, day="2026-12-15")
    own = api.get("/api/v1/dashboard?year=2026&month=12", headers=headers_a).json()
    assert own["income_minor"] == 300
    assert own["expense_minor"] == 200
    assert own["balance_minor"] == 100
    assert own["savings_rate_bps"] == 3333
    assert own["currency_code"] == "LKR"
    other = api.get("/api/v1/dashboard?year=2026&month=12", headers=headers_b).json()
    assert other["income_minor"] == 50_000
    assert other["expense_minor"] == 0
    delete_user(user_a)
    delete_user(user_b)
