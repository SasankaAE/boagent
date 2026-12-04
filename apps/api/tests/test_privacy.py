import csv
import io
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from app.account import csv_cell
from app.db import AppSession, get_engine
from app.main import app, install_test_jwks
from app.money import decimal_amount
from app.settings import Settings
from tests.conftest import settings_for_tests
from tests.jwt_keys import public_jwk, sign

OWNER_EMAIL = "privacy-owner@example.com"
OTHER_EMAIL = "privacy-other@example.com"
REAL_ACCOUNT = "sasankaakash22@gmail.com"
FAKE_SECRET = "test-secret-not-a-real-key"


def client(monkeypatch: object, *, secret: str = "") -> TestClient:
    install_test_jwks([public_jwk()])

    def settings() -> Settings:
        return settings_for_tests().model_copy(
            update={
                "supabase_secret_key": secret,
                "supabase_url": "https://example.supabase.co",
            }
        )

    monkeypatch.setattr("app.main.get_settings", settings)  # type: ignore[attr-defined]

    def confirm(token: str, current: object, *, expected_user_id: object) -> str:
        del token, current, expected_user_id
        return OWNER_EMAIL

    monkeypatch.setattr("app.main.fetch_confirmed_email", confirm)  # type: ignore[attr-defined]
    assert OWNER_EMAIL != REAL_ACCOUNT
    assert OTHER_EMAIL != REAL_ACCOUNT
    return TestClient(app)


def auth(user_id: object) -> dict[str, str]:
    return {"Authorization": f"Bearer {sign(subject=user_id)}"}  # type: ignore[arg-type]


def ready(api: TestClient, user_id: object) -> dict[str, str]:
    headers = auth(user_id)
    assert api.patch(
        "/api/v1/me",
        headers=headers,
        json={"currency_code": "USD", "timezone": "UTC"},
    ).status_code == 200
    return headers


def counts(user_id: object) -> dict[str, int]:
    session = AppSession(bind=get_engine())
    session.info["user_id"] = str(user_id)
    row = session.execute(
        text(
            """
            select
              (select count(*) from users) as users,
              (select count(*) from categories) as categories,
              (select count(*) from transactions) as transactions,
              (select count(*) from budgets) as budgets,
              (select count(*) from savings_goals) as goals
            """
        )
    ).one()
    session.rollback()
    session.close()
    return {
        "users": int(row.users),
        "categories": int(row.categories),
        "transactions": int(row.transactions),
        "budgets": int(row.budgets),
        "goals": int(row.goals),
    }


def category_id(api: TestClient, headers: dict[str, str], name: str) -> int:
    categories = api.get("/api/v1/categories", headers=headers).json()["categories"]
    return int(next(item["id"] for item in categories if item["name"] == name))


class FakeResponse:
    def __init__(self, status_code: int) -> None:
        self.status_code = status_code


def mock_auth_delete(monkeypatch: object, statuses: list[int]) -> list[str]:
    urls: list[str] = []

    def fake_delete(url: str, headers: dict[str, str] | None = None, timeout: float = 10) -> FakeResponse:
        del timeout
        assert headers is not None
        assert headers.get("Authorization") == f"Bearer {FAKE_SECRET}"
        assert url.startswith("https://example.supabase.co/auth/v1/admin/users/")
        assert "umqxzvvkziipswicjpvq" not in url
        assert REAL_ACCOUNT not in url
        urls.append(url)
        return FakeResponse(statuses[len(urls) - 1])

    monkeypatch.setattr("app.account.httpx.delete", fake_delete)  # type: ignore[attr-defined]
    return urls


def test_csv_cell_keeps_negative_numbers() -> None:
    assert decimal_amount(-150, "USD") == "-1.50"
    assert decimal_amount(-1000, "USD") == "-10.00"
    assert decimal_amount(-50, "USD") == "-0.50"
    assert decimal_amount(100_000, "LKR") == "1000.00"
    assert csv_cell("-1.50") == "-1.50"
    assert csv_cell("-10.00") == "-10.00"
    assert csv_cell("-0.50") == "-0.50"
    assert csv_cell("-10") == "-10"
    assert csv_cell("-2+3") == "'-2+3"
    assert csv_cell('-HYPERLINK("http://example.test")') == "'-HYPERLINK(\"http://example.test\")"
    assert csv_cell("=1+1") == "'=1+1"
    assert csv_cell("+1") == "'+1"
    assert csv_cell("-Food") == "'-Food"
    assert csv_cell("@goal") == "'@goal"
    assert csv_cell("\t=1") == "'\t=1"
    assert csv_cell("\r=1") == "'\r=1"


def test_missing_secret_refuses_before_local_delete(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    urls = mock_auth_delete(monkeypatch, [])
    api = client(monkeypatch, secret="")
    user_id = uuid4()
    headers = ready(api, user_id)
    food = category_id(api, headers, "Food")
    assert api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": food, "kind": "expense", "amount_minor": 1050, "occurred_on": "2026-12-02"},
    ).status_code == 200
    before = counts(user_id)
    refused = api.request("DELETE", "/api/v1/me", headers=headers, json={"email": OWNER_EMAIL})
    assert refused.status_code == 503
    assert refused.json()["code"] == "deletion_unavailable"
    assert counts(user_id) == before
    assert urls == []


def test_wrong_email_does_not_delete(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    urls = mock_auth_delete(monkeypatch, [204])
    api = client(monkeypatch, secret=FAKE_SECRET)
    user_id = uuid4()
    headers = ready(api, user_id)
    before = counts(user_id)
    refused = api.request("DELETE", "/api/v1/me", headers=headers, json={"email": "someone-else@example.com"})
    assert refused.status_code == 422
    assert counts(user_id) == before
    assert urls == []


def test_auth_failure_can_be_retried_without_recreating_rows(
    monkeypatch: object,
    app_engine: object,
    owner_engine: Engine,
) -> None:
    del app_engine
    urls = mock_auth_delete(monkeypatch, [500, 204])
    api = client(monkeypatch, secret=FAKE_SECRET)
    user_id = uuid4()
    headers = ready(api, user_id)
    food = category_id(api, headers, "Food")
    assert api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": food, "kind": "expense", "amount_minor": 1050, "occurred_on": "2026-12-02", "note": "keep"},
    ).status_code == 200
    assert api.put(
        "/api/v1/budgets",
        headers=headers,
        json={"category_id": food, "year": 2026, "month": 12, "amount_minor": 2000},
    ).status_code == 200
    assert api.post(
        "/api/v1/goals",
        headers=headers,
        json={"name": "House", "target_amount_minor": 5000},
    ).status_code == 200
    assert counts(user_id)["transactions"] == 1
    assert counts(user_id)["budgets"] == 1
    assert counts(user_id)["goals"] == 1

    failed = api.request("DELETE", "/api/v1/me", headers=headers, json={"email": OWNER_EMAIL})
    assert failed.status_code == 502
    assert failed.json()["code"] == "auth_delete_failed"
    assert counts(user_id) == {"users": 0, "categories": 0, "transactions": 0, "budgets": 0, "goals": 0}
    owner = AppSession(bind=owner_engine)
    marker_ids = [str(value) for value in owner.execute(text("select id from deleted_accounts")).scalars()]
    columns = [
        str(value)
        for value in owner.execute(
            text(
                """
                select column_name from information_schema.columns
                where table_schema = 'public' and table_name = 'deleted_accounts'
                order by column_name
                """
            )
        ).scalars()
    ]
    owner.rollback()
    owner.close()
    assert str(user_id) in marker_ids
    assert columns == ["id"]
    stranger = AppSession(bind=get_engine())
    stranger.info["user_id"] = str(uuid4())
    hidden = int(stranger.execute(text("select count(*) from deleted_accounts")).scalar_one())
    stranger.rollback()
    stranger.close()
    assert hidden == 0

    reloaded = api.get("/api/v1/me", headers=headers)
    assert reloaded.status_code == 403
    assert reloaded.json()["code"] == "account_deleted"
    assert counts(user_id)["users"] == 0
    assert counts(user_id)["categories"] == 0

    retried = api.request("DELETE", "/api/v1/me", headers=headers, json={"email": OWNER_EMAIL})
    assert retried.status_code == 204
    assert counts(user_id)["users"] == 0
    assert counts(user_id)["categories"] == 0
    assert len(urls) == 2
    assert urls[0].endswith(str(user_id))
    assert urls[1].endswith(str(user_id))


def test_export_escapes_formulas_and_hides_the_other_user(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    api = client(monkeypatch)
    owner = uuid4()
    other = uuid4()
    owner_headers = ready(api, owner)
    other_headers = ready(api, other)
    danger = api.post(
        "/api/v1/categories",
        headers=owner_headers,
        json={"name": "=Food", "kind": "expense", "is_discretionary": True},
    )
    assert danger.status_code == 200
    assert api.post(
        "/api/v1/transactions",
        headers=owner_headers,
        json={
            "category_id": danger.json()["id"],
            "kind": "expense",
            "amount_minor": 1050,
            "occurred_on": "2026-12-03",
            "note": "+hello",
        },
    ).status_code == 200
    for day, note in (
        ("2026-12-04", "-2+3"),
        ("2026-12-05", '-HYPERLINK("http://example.test")'),
        ("2026-12-06", "\t=cmd"),
        ("2026-12-07", "\r=cmd"),
    ):
        assert api.post(
            "/api/v1/transactions",
            headers=owner_headers,
            json={
                "category_id": danger.json()["id"],
                "kind": "expense",
                "amount_minor": 1050,
                "occurred_on": day,
                "note": note,
            },
        ).status_code == 200
    assert api.put(
        "/api/v1/budgets",
        headers=owner_headers,
        json={"category_id": danger.json()["id"], "year": 2026, "month": 12, "amount_minor": 0},
    ).status_code == 200
    assert api.post(
        "/api/v1/goals",
        headers=owner_headers,
        json={"name": "@Rainy", "target_amount_minor": 10050, "saved_amount_minor": 50},
    ).status_code == 200
    secret = api.post(
        "/api/v1/transactions",
        headers=other_headers,
        json={
            "category_id": category_id(api, other_headers, "Food"),
            "kind": "expense",
            "amount_minor": 9999,
            "occurred_on": "2026-12-03",
            "note": "OTHER-USER-ROW",
        },
    )
    assert secret.status_code == 200

    exported = api.get("/api/v1/exports/transactions.csv", headers=owner_headers)
    assert exported.status_code == 200
    assert "text/csv" in exported.headers["content-type"]
    rows = list(csv.reader(io.StringIO(exported.text)))
    assert rows[0] == ["occurred_on", "kind", "category_name", "amount", "currency_code", "note"]
    notes = {row[5]: row for row in rows[1:]}
    assert notes["'+hello"][2] == "'=Food"
    assert notes["'+hello"][3] == "10.50"
    assert notes["'-2+3"][3] == "10.50"
    assert "'-HYPERLINK(\"http://example.test\")" in notes
    assert "'\t=cmd" in notes
    assert "'\r=cmd" in notes
    assert "OTHER-USER-ROW" not in exported.text

    budgets = list(csv.reader(io.StringIO(api.get("/api/v1/exports/budgets.csv", headers=owner_headers).text)))
    assert budgets[1][2] == "'=Food"
    assert budgets[1][3] == "0.00"

    goals = list(csv.reader(io.StringIO(api.get("/api/v1/exports/goals.csv", headers=owner_headers).text)))
    assert goals[1][0] == "'@Rainy"
    assert goals[1][1] == "100.50"
    assert goals[1][2] == "0.50"
    assert goals[1][5] == "false"
    other_export = api.get("/api/v1/exports/transactions.csv", headers=other_headers).text
    assert "OTHER-USER-ROW" in other_export
    assert "=Food" not in other_export


def test_delete_leaves_the_other_user(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    urls = mock_auth_delete(monkeypatch, [204])
    api = client(monkeypatch, secret=FAKE_SECRET)
    owner = uuid4()
    other = uuid4()
    owner_headers = ready(api, owner)
    other_headers = ready(api, other)
    food = category_id(api, other_headers, "Food")
    assert api.post(
        "/api/v1/transactions",
        headers=other_headers,
        json={"category_id": food, "kind": "expense", "amount_minor": 100, "occurred_on": "2026-12-04", "note": "OTHER-USER-ROW"},
    ).status_code == 200
    assert api.request("DELETE", "/api/v1/me", headers=owner_headers, json={"email": OWNER_EMAIL}).status_code == 204
    assert counts(owner)["users"] == 0
    assert counts(other)["transactions"] == 1
    assert len(urls) == 1
    assert urls[0].endswith(str(owner))
    assert not urls[0].endswith(str(other))


def test_referenced_category_delete_fails(monkeypatch: object, app_engine: object) -> None:
    del app_engine
    api = client(monkeypatch)
    user_id = uuid4()
    headers = ready(api, user_id)
    food = category_id(api, headers, "Food")
    assert api.post(
        "/api/v1/transactions",
        headers=headers,
        json={"category_id": food, "kind": "expense", "amount_minor": 100, "occurred_on": "2026-12-04"},
    ).status_code == 200
    assert api.put(
        "/api/v1/budgets",
        headers=headers,
        json={"category_id": food, "year": 2026, "month": 12, "amount_minor": 100},
    ).status_code == 200
    session = AppSession(bind=get_engine())
    session.info["user_id"] = str(user_id)
    try:
        session.execute(text("delete from categories where id = :id"), {"id": food})
        session.commit()
        raise AssertionError("referenced category delete should fail")
    except IntegrityError:
        session.rollback()
    finally:
        session.close()
    assert counts(user_id)["categories"] == 9
    assert counts(user_id)["transactions"] == 1
    assert counts(user_id)["budgets"] == 1
