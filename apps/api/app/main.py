"""HTTP entrypoint."""

from datetime import date
from typing import Any

from fastapi import Depends, FastAPI, Header, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.account import (
    budgets_csv,
    delete_auth_user,
    delete_local_account,
    deletion_is_configured,
    goals_csv,
    transactions_csv,
)
from app.admin_plan import install_admin_route
from app.auth import Identity, JwksCache, JwksFetcher, TokenError, fetch_confirmed_email, verify_access_token
from app.budgets import delete_budget, list_budgets, upsert_budget
from app.dashboard import month_dashboard
from app.db import user_session
from app.errors import ApiError, api_error_handler, validation_error_handler
from app.goals import archive_goal, create_goal, list_goals, unarchive_goal, update_goal
from app.ledger import (
    create_category,
    create_transaction,
    delete_transaction,
    list_categories,
    list_transactions,
    update_category,
    update_transaction,
)
from app.models import User
from app.profile import account_was_deleted, apply_profile_patch, lock_state, profile_payload, provision_if_absent
from app.reports import category_lines, recommendation_fields
from app.settings import (
    Settings,
    assert_api_process_database,
    get_settings,
    production_requested,
    require_admin_token,
)

settings = get_settings()
require_admin_token(settings.admin_api_token, production=production_requested())
assert_api_process_database()
app = FastAPI(title="Boagent API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
app.add_exception_handler(ApiError, api_error_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)


def _fetch_jwks() -> list[dict[str, Any]]:
    import httpx

    current = get_settings()
    response = httpx.get(
        f"{current.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json",
        timeout=10.0,
    )
    response.raise_for_status()
    payload = response.json()
    keys = payload.get("keys") if isinstance(payload, dict) else None
    if not isinstance(keys, list):
        raise TokenError
    return keys


jwks_cache = JwksCache(_fetch_jwks)


class ProfilePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, max_length=200)
    timezone: str | None = None
    currency_code: str | None = None
    savings_target_percent: int | None = Field(default=None, ge=0, le=80)


def require_token(authorization: str | None = Header(default=None)) -> str:
    if authorization is None or not authorization.startswith("Bearer "):
        raise ApiError(401, "invalid_token", "Access token was rejected.")
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise ApiError(401, "invalid_token", "Access token was rejected.")
    return token


def require_identity(token: str = Depends(require_token)) -> Identity:
    current = get_settings()
    try:
        user_id = verify_access_token(
            token,
            issuer=current.issuer(),
            audience=current.supabase_jwt_aud,
            jwks=jwks_cache,
        )
    except TokenError as exc:
        raise ApiError(401, "invalid_token", "Access token was rejected.") from exc
    return Identity(user_id=user_id, token=token)


def _load_user(identity: Identity, current: Settings) -> dict[str, object]:
    with user_session(identity.user_id) as session:
        if account_was_deleted(session, identity.user_id):
            raise ApiError(403, "account_deleted", "This account was deleted.")
        existing = session.get(User, identity.user_id)
    if existing is None:
        email = fetch_confirmed_email(identity.token, current, expected_user_id=identity.user_id)
        with user_session(identity.user_id) as session:
            user = provision_if_absent(session, identity.user_id, email)
            return profile_payload(user, currency_locked=lock_state(session))
    with user_session(identity.user_id) as session:
        found = session.get(User, identity.user_id)
        if found is None:
            raise ApiError(401, "invalid_token", "Access token was rejected.")
        return profile_payload(found, currency_locked=lock_state(session))


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/v1/me")
def read_me(identity: Identity = Depends(require_identity)) -> dict[str, object]:
    return _load_user(identity, get_settings())


@app.patch("/api/v1/me")
def patch_me(body: ProfilePatch, identity: Identity = Depends(require_identity)) -> dict[str, object]:
    if body.currency_code is not None and body.currency_code not in {"LKR", "USD"}:
        raise ApiError(422, "validation_error", "Currency must be LKR or USD.")
    current = get_settings()
    _load_user(identity, current)
    with user_session(identity.user_id) as session:
        user = session.get(User, identity.user_id)
        if user is None:
            raise ApiError(401, "invalid_token", "Access token was rejected.")
        apply_profile_patch(
            session,
            user,
            display_name=body.display_name,
            timezone_name=body.timezone,
            currency_code=body.currency_code,
            savings_target_percent=body.savings_target_percent,
        )
        return profile_payload(user, currency_locked=lock_state(session))


class DeleteAccountBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=1, max_length=320)


@app.delete("/api/v1/me")
def delete_me(body: DeleteAccountBody, identity: Identity = Depends(require_identity)) -> Response:
    current = get_settings()
    if not deletion_is_configured(current):
        raise ApiError(503, "deletion_unavailable", "Account deletion is not available.")
    with user_session(identity.user_id) as session:
        delete_local_account(session, identity.user_id, body.email)
    delete_auth_user(identity.user_id, current)
    return Response(status_code=204)


def _csv(filename: str, body: str) -> Response:
    return Response(
        content=body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/v1/exports/transactions.csv")
def export_transactions(identity: Identity = Depends(require_identity)) -> Response:
    _ready(identity)
    with user_session(identity.user_id) as session:
        return _csv("transactions.csv", transactions_csv(session))


@app.get("/api/v1/exports/budgets.csv")
def export_budgets(identity: Identity = Depends(require_identity)) -> Response:
    _ready(identity)
    with user_session(identity.user_id) as session:
        return _csv("budgets.csv", budgets_csv(session))


@app.get("/api/v1/exports/goals.csv")
def export_goals(identity: Identity = Depends(require_identity)) -> Response:
    _ready(identity)
    with user_session(identity.user_id) as session:
        return _csv("goals.csv", goals_csv(session))


class CategoryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    kind: str
    is_discretionary: bool


class CategoryPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=80)
    is_discretionary: bool | None = None
    archived: bool | None = None


class TransactionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: int
    kind: str
    amount_minor: int
    occurred_on: date
    note: str = ""
    currency_code: str | None = None

    @field_validator("amount_minor")
    @classmethod
    def amount_is_whole(cls, value: int) -> int:
        if isinstance(value, bool):
            raise ValueError("amount must be an integer")
        return value


class TransactionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: int | None = None
    kind: str | None = None
    amount_minor: int | None = None
    occurred_on: date | None = None
    note: str | None = None
    currency_code: str | None = None


def _ready(identity: Identity) -> None:
    _load_user(identity, get_settings())


def _month_view(
    identity: Identity,
    year: int,
    month: int,
    *,
    include_categories: bool = False,
    include_goals: bool = False,
) -> dict[str, object]:
    with user_session(identity.user_id) as session:
        payload = month_dashboard(session, user_id=identity.user_id, year=year, month=month)
        user = session.get(User, identity.user_id)
        if user is None:
            raise ApiError(401, "invalid_token", "Access token was rejected.")
        income_minor = payload["income_minor"]
        expense_minor = payload["expense_minor"]
        if not isinstance(income_minor, int) or not isinstance(expense_minor, int):
            raise ApiError(500, "invalid_report", "Month totals were not integers.")
        payload.update(
            recommendation_fields(
                session,
                user,
                year=year,
                month=month,
                income_minor=income_minor,
                expense_minor=expense_minor,
            )
        )
        if include_categories:
            payload["categories"] = category_lines(session, year, month)
        if include_goals:
            payload["goals"] = list_goals(session, include_archived=False)["goals"]
        return payload


@app.get("/api/v1/categories")
def read_categories(
    include_archived: bool = False,
    identity: Identity = Depends(require_identity),
) -> dict[str, object]:
    _ready(identity)
    with user_session(identity.user_id) as session:
        return {"categories": list_categories(session, include_archived=include_archived)}


@app.post("/api/v1/categories")
def post_category(body: CategoryBody, identity: Identity = Depends(require_identity)) -> dict[str, object]:
    _ready(identity)
    with user_session(identity.user_id) as session:
        return create_category(
            session,
            user_id=identity.user_id,
            name=body.name,
            kind=body.kind,
            is_discretionary=body.is_discretionary,
        )


@app.patch("/api/v1/categories/{category_id}")
def patch_category(
    category_id: int,
    body: CategoryPatch,
    identity: Identity = Depends(require_identity),
) -> dict[str, object]:
    _ready(identity)
    with user_session(identity.user_id) as session:
        return update_category(
            session,
            category_id,
            user_id=identity.user_id,
            name=body.name,
            is_discretionary=body.is_discretionary,
            archived=body.archived,
        )


@app.get("/api/v1/transactions")
def read_transactions(
    year: int,
    month: int,
    offset: int = 0,
    limit: int = 50,
    category_id: int | None = None,
    identity: Identity = Depends(require_identity),
) -> dict[str, object]:
    _ready(identity)
    with user_session(identity.user_id) as session:
        return list_transactions(
            session,
            year=year,
            month=month,
            offset=offset,
            limit=limit,
            category_id=category_id,
        )


@app.post("/api/v1/transactions")
def post_transaction(body: TransactionBody, identity: Identity = Depends(require_identity)) -> dict[str, object]:
    _ready(identity)
    with user_session(identity.user_id) as session:
        return create_transaction(
            session,
            user_id=identity.user_id,
            category_id=body.category_id,
            kind=body.kind,
            amount_minor=body.amount_minor,
            occurred_on=body.occurred_on,
            note=body.note,
            currency_code=body.currency_code,
        )


@app.patch("/api/v1/transactions/{transaction_id}")
def patch_transaction(
    transaction_id: int,
    body: TransactionPatch,
    identity: Identity = Depends(require_identity),
) -> dict[str, object]:
    _ready(identity)
    with user_session(identity.user_id) as session:
        return update_transaction(
            session,
            transaction_id,
            user_id=identity.user_id,
            category_id=body.category_id,
            kind=body.kind,
            amount_minor=body.amount_minor,
            occurred_on=body.occurred_on,
            note=body.note,
            currency_code=body.currency_code,
        )


class BudgetBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: int
    year: int
    month: int
    amount_minor: int
    currency_code: str | None = None

    @field_validator("amount_minor")
    @classmethod
    def amount_is_whole(cls, value: int) -> int:
        if isinstance(value, bool):
            raise ValueError("amount must be an integer")
        return value


@app.get("/api/v1/dashboard")
def read_dashboard(
    year: int,
    month: int,
    identity: Identity = Depends(require_identity),
) -> dict[str, object]:
    _ready(identity)
    return _month_view(identity, year, month, include_goals=True)


@app.get("/api/v1/reports/{year}/{month}")
def read_report(
    year: int,
    month: int,
    identity: Identity = Depends(require_identity),
) -> dict[str, object]:
    _ready(identity)
    return _month_view(identity, year, month, include_categories=True)


class GoalBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    target_amount_minor: int
    saved_amount_minor: int = 0
    target_date: date | None = None
    currency_code: str | None = None

    @field_validator("target_amount_minor", "saved_amount_minor")
    @classmethod
    def amount_is_whole(cls, value: int) -> int:
        if isinstance(value, bool):
            raise ValueError("amount must be an integer")
        return value


class GoalPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    target_amount_minor: int | None = None
    saved_amount_minor: int | None = None
    target_date: date | None = None

    @field_validator("target_amount_minor", "saved_amount_minor")
    @classmethod
    def amount_is_whole(cls, value: int | None) -> int | None:
        if isinstance(value, bool):
            raise ValueError("amount must be an integer")
        return value


@app.get("/api/v1/goals")
def read_goals(
    include_archived: bool = False,
    identity: Identity = Depends(require_identity),
) -> dict[str, object]:
    _ready(identity)
    with user_session(identity.user_id) as session:
        return list_goals(session, include_archived=include_archived)


@app.post("/api/v1/goals")
def post_goal(body: GoalBody, identity: Identity = Depends(require_identity)) -> dict[str, object]:
    _ready(identity)
    with user_session(identity.user_id) as session:
        return create_goal(
            session,
            user_id=identity.user_id,
            name=body.name,
            target_amount_minor=body.target_amount_minor,
            saved_amount_minor=body.saved_amount_minor,
            target_date=body.target_date,
            currency_code=body.currency_code,
        )


@app.patch("/api/v1/goals/{goal_id}")
def patch_goal(
    goal_id: int,
    body: GoalPatch,
    identity: Identity = Depends(require_identity),
) -> dict[str, object]:
    _ready(identity)
    with user_session(identity.user_id) as session:
        return update_goal(
            session,
            goal_id,
            name=body.name,
            target_amount_minor=body.target_amount_minor,
            saved_amount_minor=body.saved_amount_minor,
            target_date=body.target_date,
            target_date_set="target_date" in body.model_fields_set,
        )


@app.post("/api/v1/goals/{goal_id}/archive")
def post_archive_goal(goal_id: int, identity: Identity = Depends(require_identity)) -> dict[str, object]:
    _ready(identity)
    with user_session(identity.user_id) as session:
        return archive_goal(session, goal_id)


@app.post("/api/v1/goals/{goal_id}/unarchive")
def post_unarchive_goal(goal_id: int, identity: Identity = Depends(require_identity)) -> dict[str, object]:
    _ready(identity)
    with user_session(identity.user_id) as session:
        return unarchive_goal(session, identity.user_id, goal_id)


@app.get("/api/v1/budgets")
def read_budgets(
    year: int,
    month: int,
    identity: Identity = Depends(require_identity),
) -> dict[str, object]:
    _ready(identity)
    with user_session(identity.user_id) as session:
        return list_budgets(session, year=year, month=month)


@app.put("/api/v1/budgets")
def put_budget(body: BudgetBody, identity: Identity = Depends(require_identity)) -> dict[str, object]:
    _ready(identity)
    with user_session(identity.user_id) as session:
        return upsert_budget(
            session,
            user_id=identity.user_id,
            category_id=body.category_id,
            year=body.year,
            month=body.month,
            amount_minor=body.amount_minor,
            currency_code=body.currency_code,
        )


@app.delete("/api/v1/budgets", status_code=204)
def remove_budget(
    category_id: int,
    year: int,
    month: int,
    identity: Identity = Depends(require_identity),
) -> Response:
    _ready(identity)
    with user_session(identity.user_id) as session:
        delete_budget(session, category_id=category_id, year=year, month=month)
    return Response(status_code=204)


@app.delete("/api/v1/transactions/{transaction_id}", status_code=204)
def remove_transaction(transaction_id: int, identity: Identity = Depends(require_identity)) -> Response:
    _ready(identity)
    with user_session(identity.user_id) as session:
        delete_transaction(session, transaction_id)
    return Response(status_code=204)


def replace_jwks_fetcher(fetcher: JwksFetcher) -> None:
    global jwks_cache
    jwks_cache = JwksCache(fetcher)


def install_test_jwks(keys: list[dict[str, Any]]) -> None:
    jwks_cache.install(keys)


install_admin_route(app)
