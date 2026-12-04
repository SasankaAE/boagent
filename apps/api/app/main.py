"""HTTP entrypoint."""

from typing import Any

from fastapi import Depends, FastAPI, Header
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field

from app.auth import Identity, JwksCache, JwksFetcher, TokenError, fetch_confirmed_email, verify_access_token
from app.db import user_session
from app.errors import ApiError, api_error_handler, validation_error_handler
from app.models import User
from app.profile import apply_profile_patch, lock_state, profile_payload, provision_if_absent
from app.settings import Settings, get_settings

settings = get_settings()
app = FastAPI(title="Boagent API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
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


def replace_jwks_fetcher(fetcher: JwksFetcher) -> None:
    global jwks_cache
    jwks_cache = JwksCache(fetcher)


def install_test_jwks(keys: list[dict[str, Any]]) -> None:
    jwks_cache.install(keys)
