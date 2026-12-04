import secrets
import threading
from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.admin_plan import install_admin_route
from app.db import AppSession, get_engine
from app.main import app, install_test_jwks
from app.models import User
from app.settings import Settings
from tests.conftest import assert_not_superuser, settings_for_tests
from tests.jwt_keys import public_jwk, sign


def client(monkeypatch: object, *, admin_token: str = "") -> TestClient:
    install_test_jwks([public_jwk()])

    def settings() -> Settings:
        base = settings_for_tests()
        return base.model_copy(update={"admin_api_token": admin_token})

    monkeypatch.setattr("app.main.get_settings", settings)  # type: ignore[attr-defined]
    monkeypatch.setattr("app.admin_plan.get_settings", settings)  # type: ignore[attr-defined]
    monkeypatch.setattr(
        "app.entitlements.clock",
        lambda: datetime(2026, 12, 15, tzinfo=UTC),
    )

    def confirm(token: str, settings: object, *, expected_user_id: object) -> str:
        del token, settings, expected_user_id
        return "limits@example.com"

    monkeypatch.setattr("app.main.fetch_confirmed_email", confirm)  # type: ignore[attr-defined]
    install_admin_route(app)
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


def fill_transactions(user_id: object, category_id: int, count: int, day: str) -> None:
    session = AppSession(bind=get_engine())
    session.info["user_id"] = str(user_id)
    session.execute(
        text(
            """
            insert into transactions
              (user_id, category_id, kind, amount_minor, currency_code, occurred_on)
            select :user_id, :category_id, 'expense', 1, 'USD', :day
            from generate_series(1, :count)
            """
        ),
        {"user_id": user_id, "category_id": category_id, "day": day, "count": count},
    )
    session.commit()
    session.close()


def ready_user(api: TestClient) -> tuple[object, dict[str, str]]:
    user_id = uuid4()
    headers = auth(user_id)
    assert api.patch("/api/v1/me", headers=headers, json={"currency_code": "USD", "timezone": "UTC"}).status_code == 200
    return user_id, headers


def test_free_limits_stop_at_the_cap_and_one_over(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    api = client(monkeypatch)
    user_id, headers = ready_user(api)
    food = category_id(api, headers, "Food")
    added = api.post(
        "/api/v1/categories",
        headers=headers,
        json={"name": "Pets", "kind": "expense", "is_discretionary": True},
    )
    assert added.status_code == 200
    extra = api.post(
        "/api/v1/categories",
        headers=headers,
        json={"name": "Hobbies", "kind": "expense", "is_discretionary": True},
    )
    assert extra.status_code == 403
    assert extra.json()["code"] == "plan_limit"

    first_goal = api.post("/api/v1/goals", headers=headers, json={"name": "House", "target_amount_minor": 1000})
    assert first_goal.status_code == 200
    second_goal = api.post("/api/v1/goals", headers=headers, json={"name": "Car", "target_amount_minor": 1000})
    assert second_goal.status_code == 403
    assert second_goal.json()["code"] == "plan_limit"

    current = api.put(
        "/api/v1/budgets",
        headers=headers,
        json={"category_id": food, "year": 2026, "month": 12, "amount_minor": 100},
    )
    assert current.status_code == 200
    previous = api.put(
        "/api/v1/budgets",
        headers=headers,
        json={"category_id": food, "year": 2026, "month": 11, "amount_minor": 100},
    )
    assert previous.status_code == 403
    assert previous.json()["code"] == "plan_limit"
    future_budget = api.put(
        "/api/v1/budgets",
        headers=headers,
        json={"category_id": food, "year": 2027, "month": 1, "amount_minor": 100},
    )
    assert future_budget.status_code == 403
    assert future_budget.json()["code"] == "plan_limit"
    future_tx = api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": food, "kind": "expense", "amount_minor": 1, "occurred_on": "2027-01-02"},
    )
    assert future_tx.status_code == 403
    assert future_tx.json()["code"] == "plan_limit"
    archived = api.patch(
        f"/api/v1/categories/{added.json()['id']}",
        headers=headers,
        json={"archived": True},
    )
    assert archived.status_code == 200
    replacement = api.post(
        "/api/v1/categories",
        headers=headers,
        json={"name": "Hobbies", "kind": "expense", "is_discretionary": True},
    )
    assert replacement.status_code == 200
    restored = api.patch(
        f"/api/v1/categories/{added.json()['id']}",
        headers=headers,
        json={"archived": False},
    )
    assert restored.status_code == 403
    assert restored.json()["code"] == "plan_limit"
    categories = api.get("/api/v1/categories?include_archived=true", headers=headers).json()["categories"]
    pets = next(item for item in categories if item["name"] == "Pets")
    assert pets["archived_at"] is not None

    fill_transactions(user_id, food, 79, "2026-12-02")
    eightieth = api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": food, "kind": "expense", "amount_minor": 1, "occurred_on": "2026-12-03"},
    )
    assert eightieth.status_code == 200
    eighty_first = api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": food, "kind": "expense", "amount_minor": 1, "occurred_on": "2026-12-04"},
    )
    assert eighty_first.status_code == 403
    assert eighty_first.json()["code"] == "plan_limit"
    listed = api.get("/api/v1/transactions?year=2026&month=12", headers=headers).json()
    assert listed["total"] == 80
    delete_user(user_id)


def test_parallel_writes_cannot_pass_the_free_transaction_cap(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    api = client(monkeypatch)
    user_id, headers = ready_user(api)
    food = category_id(api, headers, "Food")
    fill_transactions(user_id, food, 79, "2026-12-02")
    results: list[int] = []

    def post_one() -> None:
        response = api.post(
            "/api/v1/transactions",
            headers=headers,
            json={"category_id": food, "kind": "expense", "amount_minor": 1, "occurred_on": "2026-12-05"},
        )
        results.append(response.status_code)

    first = threading.Thread(target=post_one)
    second = threading.Thread(target=post_one)
    first.start()
    second.start()
    first.join()
    second.join()
    assert sorted(results) == [200, 403]
    listed = api.get("/api/v1/transactions?year=2026&month=12", headers=headers).json()
    assert listed["total"] == 80
    delete_user(user_id)


def _race(calls: list[object]) -> list[int]:
    barrier = threading.Barrier(len(calls))
    results: list[int] = []

    def run(call: object) -> None:
        barrier.wait()
        response = call()  # type: ignore[operator]
        results.append(response.status_code)

    threads = [threading.Thread(target=run, args=(call,)) for call in calls]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return sorted(results)


def test_parallel_category_and_goal_writes_stop_at_the_cap(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    api = client(monkeypatch)
    user_id, headers = ready_user(api)
    created = _race(
        [
            lambda: api.post(
                "/api/v1/categories",
                headers=headers,
                json={"name": "Pets", "kind": "expense", "is_discretionary": True},
            ),
            lambda: api.post(
                "/api/v1/categories",
                headers=headers,
                json={"name": "Hobbies", "kind": "expense", "is_discretionary": True},
            ),
        ]
    )
    assert created == [200, 403]
    active = api.get("/api/v1/categories", headers=headers).json()["categories"]
    assert len(active) == 10
    winner = next(item for item in active if item["name"] in {"Pets", "Hobbies"})
    assert api.patch(f"/api/v1/categories/{winner['id']}", headers=headers, json={"archived": True}).status_code == 200

    set_plan(user_id, "pro")
    first = api.post(
        "/api/v1/categories",
        headers=headers,
        json={"name": "Spare one", "kind": "expense", "is_discretionary": True},
    )
    second = api.post(
        "/api/v1/categories",
        headers=headers,
        json={"name": "Spare two", "kind": "expense", "is_discretionary": True},
    )
    assert first.status_code == 200
    assert second.status_code == 200
    assert api.patch(f"/api/v1/categories/{first.json()['id']}", headers=headers, json={"archived": True}).status_code == 200
    assert api.patch(f"/api/v1/categories/{second.json()['id']}", headers=headers, json={"archived": True}).status_code == 200
    set_plan(user_id, "free")
    restored = _race(
        [
            lambda: api.patch(
                f"/api/v1/categories/{first.json()['id']}",
                headers=headers,
                json={"archived": False},
            ),
            lambda: api.patch(
                f"/api/v1/categories/{second.json()['id']}",
                headers=headers,
                json={"archived": False},
            ),
        ]
    )
    assert restored == [200, 403]
    listed = api.get("/api/v1/categories?include_archived=true", headers=headers).json()["categories"]
    assert sum(1 for item in listed if item["archived_at"] is None) == 10

    goals = _race(
        [
            lambda: api.post("/api/v1/goals", headers=headers, json={"name": "House", "target_amount_minor": 1000}),
            lambda: api.post("/api/v1/goals", headers=headers, json={"name": "Car", "target_amount_minor": 1000}),
        ]
    )
    assert goals == [200, 403]
    current_goals = api.get("/api/v1/goals", headers=headers).json()["goals"]
    assert len(current_goals) == 1
    assert api.post(f"/api/v1/goals/{current_goals[0]['id']}/archive", headers=headers).status_code == 200

    set_plan(user_id, "pro")
    older = api.post("/api/v1/goals", headers=headers, json={"name": "Older", "target_amount_minor": 1000})
    newer = api.post("/api/v1/goals", headers=headers, json={"name": "Newer", "target_amount_minor": 1000})
    assert older.status_code == 200
    assert newer.status_code == 200
    assert api.post(f"/api/v1/goals/{older.json()['id']}/archive", headers=headers).status_code == 200
    assert api.post(f"/api/v1/goals/{newer.json()['id']}/archive", headers=headers).status_code == 200
    set_plan(user_id, "free")
    goal_restore = _race(
        [
            lambda: api.post(f"/api/v1/goals/{older.json()['id']}/unarchive", headers=headers),
            lambda: api.post(f"/api/v1/goals/{newer.json()['id']}/unarchive", headers=headers),
        ]
    )
    assert goal_restore == [200, 403]
    visible = api.get("/api/v1/goals?include_archived=true", headers=headers).json()["goals"]
    assert sum(1 for item in visible if item["archived"] is False) == 1
    delete_user(user_id)


def test_free_month_follows_asia_colombo(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    api = client(monkeypatch)
    monkeypatch.setattr(
        "app.entitlements.clock",
        lambda: datetime(2026, 12, 31, 19, 0, tzinfo=UTC),
    )
    _user_id, headers = ready_user(api)
    assert api.patch("/api/v1/me", headers=headers, json={"timezone": "Asia/Colombo"}).status_code == 200
    food = category_id(api, headers, "Food")
    january = api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": food, "kind": "expense", "amount_minor": 1, "occurred_on": "2027-01-02"},
    )
    assert january.status_code == 200
    december = api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": food, "kind": "expense", "amount_minor": 1, "occurred_on": "2026-12-31"},
    )
    assert december.status_code == 403
    assert december.json()["code"] == "plan_limit"
    january_budget = api.put(
        "/api/v1/budgets",
        headers=headers,
        json={"category_id": food, "year": 2027, "month": 1, "amount_minor": 100},
    )
    assert january_budget.status_code == 200
    december_budget = api.put(
        "/api/v1/budgets",
        headers=headers,
        json={"category_id": food, "year": 2026, "month": 12, "amount_minor": 100},
    )
    assert december_budget.status_code == 403
    assert december_budget.json()["code"] == "plan_limit"
    delete_user(_user_id)


def test_edits_and_unarchiving_cannot_bypass_free_limits(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    api = client(monkeypatch)
    user_id, headers = ready_user(api)
    set_plan(user_id, "pro")
    food = category_id(api, headers, "Food")
    salary = category_id(api, headers, "Salary")
    older = api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": food, "kind": "expense", "amount_minor": 1, "occurred_on": "2026-11-02"},
    )
    assert older.status_code == 200
    older_id = older.json()["id"]
    set_plan(user_id, "free")
    fill_transactions(user_id, food, 80, "2026-12-02")
    moved = api.patch(
        f"/api/v1/transactions/{older_id}",
        headers=headers,
        json={"occurred_on": "2026-12-06"},
    )
    assert moved.status_code == 403
    assert moved.json()["code"] == "plan_limit"
    changed_kind = api.patch(
        f"/api/v1/transactions/{older_id}",
        headers=headers,
        json={"category_id": salary, "kind": "income"},
    )
    assert changed_kind.status_code == 403
    assert changed_kind.json()["code"] == "plan_limit"
    november = api.get("/api/v1/transactions?year=2026&month=11", headers=headers).json()
    assert november["total"] == 1
    assert november["items"][0]["kind"] == "expense"
    assert november["items"][0]["occurred_on"] == "2026-11-02"
    december = api.get("/api/v1/transactions?year=2026&month=12", headers=headers).json()
    assert december["total"] == 80
    salary = category_id(api, headers, "Salary")
    kept = api.patch(
        f"/api/v1/transactions/{december['items'][0]['id']}",
        headers=headers,
        json={"category_id": salary, "kind": "income"},
    )
    assert kept.status_code == 200
    assert api.get("/api/v1/transactions?year=2026&month=12", headers=headers).json()["total"] == 80

    house = api.post("/api/v1/goals", headers=headers, json={"name": "House", "target_amount_minor": 1000})
    assert house.status_code == 200
    assert api.post(f"/api/v1/goals/{house.json()['id']}/archive", headers=headers).status_code == 200
    car = api.post("/api/v1/goals", headers=headers, json={"name": "Car", "target_amount_minor": 1000})
    assert car.status_code == 200
    restored = api.post(f"/api/v1/goals/{house.json()['id']}/unarchive", headers=headers)
    assert restored.status_code == 403
    assert restored.json()["code"] == "plan_limit"
    listed = api.get("/api/v1/goals?include_archived=true", headers=headers).json()["goals"]
    archived = next(item for item in listed if item["name"] == "House")
    assert archived["archived"] is True
    delete_user(user_id)


def test_pro_limits_stop_at_the_cap_and_one_over(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    api = client(monkeypatch)
    user_id, headers = ready_user(api)
    set_plan(user_id, "pro")
    food = category_id(api, headers, "Food")
    session = AppSession(bind=get_engine())
    session.info["user_id"] = str(user_id)
    session.execute(
        text(
            """
            insert into categories (user_id, name, kind, is_discretionary)
            select :user_id, 'Extra ' || g, 'expense', true
            from generate_series(1, 40) as g
            """
        ),
        {"user_id": user_id},
    )
    session.execute(
        text(
            """
            insert into savings_goals (user_id, name, currency_code, target_amount_minor)
            select :user_id, 'Goal ' || g, 'USD', 1000
            from generate_series(1, 19) as g
            """
        ),
        {"user_id": user_id},
    )
    session.commit()
    session.close()
    fiftieth = api.post(
        "/api/v1/categories",
        headers=headers,
        json={"name": "Last category", "kind": "expense", "is_discretionary": True},
    )
    assert fiftieth.status_code == 200
    over_category = api.post(
        "/api/v1/categories",
        headers=headers,
        json={"name": "Over category", "kind": "expense", "is_discretionary": True},
    )
    assert over_category.status_code == 403
    twentieth = api.post("/api/v1/goals", headers=headers, json={"name": "Last goal", "target_amount_minor": 1000})
    assert twentieth.status_code == 200
    over_goal = api.post("/api/v1/goals", headers=headers, json={"name": "Over goal", "target_amount_minor": 1000})
    assert over_goal.status_code == 403
    assert api.post(f"/api/v1/goals/{twentieth.json()['id']}/archive", headers=headers).status_code == 200
    replacement_goal = api.post(
        "/api/v1/goals",
        headers=headers,
        json={"name": "Replacement goal", "target_amount_minor": 1000},
    )
    assert replacement_goal.status_code == 200
    restored_goal = api.post(f"/api/v1/goals/{twentieth.json()['id']}/unarchive", headers=headers)
    assert restored_goal.status_code == 403
    assert restored_goal.json()["code"] == "plan_limit"

    edge = api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": food, "kind": "expense", "amount_minor": 1, "occurred_on": "2024-12-01"},
    )
    assert edge.status_code == 200
    too_old = api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": food, "kind": "expense", "amount_minor": 1, "occurred_on": "2024-11-01"},
    )
    assert too_old.status_code == 403
    assert too_old.json()["code"] == "plan_limit"
    budget_edge = api.put(
        "/api/v1/budgets",
        headers=headers,
        json={"category_id": food, "year": 2024, "month": 12, "amount_minor": 100},
    )
    assert budget_edge.status_code == 200
    budget_old = api.put(
        "/api/v1/budgets",
        headers=headers,
        json={"category_id": food, "year": 2024, "month": 11, "amount_minor": 100},
    )
    assert budget_old.status_code == 403
    future_tx = api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": food, "kind": "expense", "amount_minor": 1, "occurred_on": "2027-01-02"},
    )
    assert future_tx.status_code == 403
    future_budget = api.put(
        "/api/v1/budgets",
        headers=headers,
        json={"category_id": food, "year": 2027, "month": 1, "amount_minor": 100},
    )
    assert future_budget.status_code == 403

    fill_transactions(user_id, food, 1999, "2026-12-02")
    two_thousandth = api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": food, "kind": "expense", "amount_minor": 1, "occurred_on": "2026-12-08"},
    )
    assert two_thousandth.status_code == 200
    over_tx = api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": food, "kind": "expense", "amount_minor": 1, "occurred_on": "2026-12-09"},
    )
    assert over_tx.status_code == 403
    assert over_tx.json()["code"] == "plan_limit"
    assert api.get("/api/v1/transactions?year=2026&month=12", headers=headers).json()["total"] == 2000
    delete_user(user_id)


def test_downgrade_keeps_old_months_readable(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    api = client(monkeypatch)
    user_id, headers = ready_user(api)
    set_plan(user_id, "pro")
    food = category_id(api, headers, "Food")
    salary = category_id(api, headers, "Salary")
    assert api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": salary, "kind": "income", "amount_minor": 10_000, "occurred_on": "2026-11-01"},
    ).status_code == 200
    assert api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": food, "kind": "expense", "amount_minor": 8_000, "occurred_on": "2026-11-02"},
    ).status_code == 200
    assert api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": category_id(api, headers, "Transport"), "kind": "expense", "amount_minor": 3_000, "occurred_on": "2026-11-03"},
    ).status_code == 200
    assert api.put(
        "/api/v1/budgets",
        headers=headers,
        json={"category_id": food, "year": 2026, "month": 11, "amount_minor": 5_000},
    ).status_code == 200
    set_plan(user_id, "free")
    listed = api.get("/api/v1/transactions?year=2026&month=11", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 3
    report = api.get("/api/v1/reports/2026/11?all=true", headers=headers)
    assert report.status_code == 200
    assert report.json()["expense_minor"] == 11_000
    assert len(report.json()["recommendations"]) == 1
    assert report.json()["recommendations_omitted"] >= 1
    dashboard = api.get("/api/v1/dashboard?year=2026&month=11&all=true", headers=headers)
    assert dashboard.status_code == 200
    assert dashboard.json()["expense_minor"] == 11_000
    assert len(dashboard.json()["recommendations"]) == 1
    assert dashboard.json()["recommendations_omitted"] >= 1
    blocked = api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": food, "kind": "expense", "amount_minor": 1, "occurred_on": "2026-11-04"},
    )
    assert blocked.status_code == 403
    assert blocked.json()["code"] == "plan_limit"
    delete_user(user_id)


def test_admin_plan_route_and_database_function(monkeypatch: object, app_engine: object, owner_engine: object) -> None:
    assert_not_superuser(app_engine)
    assert_not_superuser(owner_engine)
    absent = client(monkeypatch)
    user_id, headers = ready_user(absent)
    missing = absent.post("/api/v1/admin/plan", json={"user_id": str(user_id), "plan": "pro"})
    assert missing.status_code == 404
    assert absent.get("/api/v1/me", headers=headers).json()["plan"] == "free"

    token = secrets.token_hex(16)
    present = client(monkeypatch, admin_token=token)
    wrong = present.post(
        "/api/v1/admin/plan",
        headers={"Authorization": f"Bearer {secrets.token_hex(16)}"},
        json={"user_id": str(user_id), "plan": "pro"},
    )
    assert wrong.status_code == 401
    assert present.get("/api/v1/me", headers=headers).json()["plan"] == "free"
    changed = present.post(
        "/api/v1/admin/plan",
        headers={"Authorization": f"Bearer {token}"},
        json={"user_id": str(user_id), "plan": "pro"},
    )
    assert changed.status_code == 200
    assert changed.json() == {"user_id": str(user_id), "plan": "pro"}
    assert present.get("/api/v1/me", headers=headers).json()["plan"] == "pro"
    other = uuid4()
    leaked = present.get("/api/v1/transactions?year=2026&month=12", headers={"Authorization": f"Bearer {token}"})
    assert leaked.status_code == 401
    missing_user = present.post(
        "/api/v1/admin/plan",
        headers={"Authorization": f"Bearer {token}"},
        json={"user_id": str(other), "plan": "pro"},
    )
    assert missing_user.status_code == 404

    denied = AppSession(bind=app_engine)
    denied.info["user_id"] = str(user_id)
    with pytest_raises_db():
        denied.execute(
            text("select admin_set_plan(cast(:target as uuid), 'free')"),
            {"target": user_id},
        )
        denied.commit()
    denied.rollback()
    denied.close()
    assert present.get("/api/v1/me", headers=headers).json()["plan"] == "pro"

    session = AppSession(bind=app_engine)
    session.info["admin_request"] = True
    with pytest_raises_db():
        session.execute(text("select admin_set_plan(cast(:target as uuid), 'pro')"), {"target": uuid4()})
        session.commit()
    session.rollback()
    public_execute = session.scalar(
        text("select has_function_privilege('public', 'admin_set_plan(uuid, text)', 'execute')")
    )
    app_execute = session.scalar(
        text("select has_function_privilege('boagent_app', 'admin_set_plan(uuid, text)', 'execute')")
    )
    owner = session.execute(
        text(
            """
            select r.rolname, r.rolsuper, r.rolbypassrls, p.prosecdef
            from pg_proc p
            join pg_roles r on r.oid = p.proowner
            where p.proname = 'admin_set_plan'
            """
        )
    ).one()
    session.close()
    assert public_execute is False
    assert app_execute is True
    assert owner.rolname == "boagent_owner"
    assert owner.rolsuper is False
    assert owner.rolbypassrls is False
    assert owner.prosecdef is True
    install_admin_route_empty(monkeypatch)
    delete_user(user_id)


def pytest_raises_db():
    import pytest

    return pytest.raises(DBAPIError)


def install_admin_route_empty(monkeypatch: object) -> None:
    monkeypatch.setattr("app.main.get_settings", settings_for_tests)  # type: ignore[attr-defined]
    monkeypatch.setattr("app.admin_plan.get_settings", settings_for_tests)  # type: ignore[attr-defined]
    install_admin_route(app)
