"""Admin plan changes. The route exists only when ADMIN_API_TOKEN is set."""

import hashlib
import hmac
from uuid import UUID

from fastapi import FastAPI, Header
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db import user_session
from app.errors import ApiError
from app.settings import get_settings

ADMIN_PLAN_PATH = "/api/v1/admin/plan"


class AdminPlanBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    plan: str


def token_matches(provided: str, expected: str) -> bool:
    if not expected:
        return False
    given = hashlib.sha256(provided.encode()).digest()
    wanted = hashlib.sha256(expected.encode()).digest()
    return hmac.compare_digest(given, wanted)


def admin_plan(
    body: AdminPlanBody,
    authorization: str | None = Header(default=None),
) -> dict[str, object]:
    expected = get_settings().admin_api_token
    provided = ""
    if authorization and authorization.lower().startswith("bearer "):
        provided = authorization[7:]
    if not token_matches(provided, expected):
        raise ApiError(401, "invalid_token", "Access token was rejected.")
    if body.plan not in {"free", "pro"}:
        raise ApiError(422, "validation_error", "Plan must be free or pro.")
    try:
        with user_session(None, admin_request=True) as session:
            session.execute(
                text("select admin_set_plan(cast(:target as uuid), :plan)"),
                {"target": body.user_id, "plan": body.plan},
            )
    except DBAPIError as exc:
        detail = str(getattr(exc, "orig", exc))
        if "user not found" in detail:
            raise ApiError(404, "not_found", "User was not found.") from exc
        raise ApiError(403, "plan_limit", "Plan was not changed.") from exc
    return {"user_id": str(body.user_id), "plan": body.plan}


def install_admin_route(application: FastAPI) -> None:
    application.router.routes = [
        route
        for route in application.router.routes
        if getattr(route, "path", None) != ADMIN_PLAN_PATH
    ]
    application.openapi_schema = None
    if not get_settings().admin_api_token:
        return
    application.add_api_route(ADMIN_PLAN_PATH, admin_plan, methods=["POST"])
