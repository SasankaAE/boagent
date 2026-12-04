"""Supabase access-token checks. Symmetric algorithms are rejected."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx
import jwt
from jwt import PyJWK

from app.errors import ApiError
from app.settings import Settings

JwksFetcher = Callable[[], list[dict[str, Any]]]


class TokenError(Exception):
    pass


@dataclass
class Identity:
    user_id: UUID
    token: str


class JwksCache:
    def __init__(self, fetcher: JwksFetcher) -> None:
        self._fetcher = fetcher
        self._keys: dict[str, Any] = {}
        self._fetched_at = 0.0

    def install(self, keys: list[dict[str, Any]]) -> None:
        self._keys = {str(item["kid"]): PyJWK.from_dict(item).key for item in keys}
        self._fetched_at = time.time()

    def key_for(self, kid: str) -> Any:
        self._refresh_if_due()
        key = self._keys.get(kid)
        if key is None:
            self._refresh(required=False)
            key = self._keys.get(kid)
        if key is None:
            raise TokenError
        return key

    def _refresh_if_due(self) -> None:
        if not self._keys or time.time() - self._fetched_at >= 3600:
            self._refresh(required=not self._keys)

    def _refresh(self, *, required: bool) -> None:
        try:
            payload = self._fetcher()
        except Exception:
            if required:
                raise TokenError from None
            return
        self._keys = {str(item["kid"]): PyJWK.from_dict(item).key for item in payload}
        self._fetched_at = time.time()


def verify_access_token(
    token: str,
    *,
    issuer: str,
    audience: str,
    jwks: JwksCache,
) -> UUID:
    try:
        header = jwt.get_unverified_header(token)
    except jwt.InvalidTokenError as exc:
        raise TokenError from exc
    algorithm = header.get("alg")
    kid = header.get("kid")
    if algorithm not in {"ES256", "RS256"} or not isinstance(kid, str):
        raise TokenError
    key = jwks.key_for(kid)
    try:
        payload = jwt.decode(
            token,
            key,
            algorithms=["ES256", "RS256"],
            audience=audience,
            issuer=issuer,
            leeway=60,
            options={"require": ["exp", "sub", "iss", "aud"]},
        )
    except jwt.InvalidTokenError as exc:
        raise TokenError from exc
    subject = payload.get("sub")
    try:
        return UUID(str(subject))
    except ValueError as exc:
        raise TokenError from exc


def fetch_confirmed_email(token: str, settings: Settings, *, expected_user_id: UUID) -> str:
    if not settings.supabase_url:
        raise ApiError(401, "invalid_token", "Access token was rejected.")
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    if settings.supabase_publishable_key:
        headers["apikey"] = settings.supabase_publishable_key
    try:
        response = httpx.get(
            f"{settings.supabase_url.rstrip('/')}/auth/v1/user",
            headers=headers,
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        raise ApiError(401, "invalid_token", "Access token was rejected.") from exc
    if response.status_code != 200:
        raise ApiError(401, "invalid_token", "Access token was rejected.")
    body = response.json()
    if not isinstance(body, dict) or not body.get("email_confirmed_at"):
        raise ApiError(403, "email_unverified", "Confirm your email before continuing.")
    email = body.get("email")
    confirmed_id = body.get("id")
    if not isinstance(email, str) or not email or not isinstance(confirmed_id, str):
        raise ApiError(401, "invalid_token", "Access token was rejected.")
    try:
        if UUID(confirmed_id) != expected_user_id:
            raise ApiError(401, "invalid_token", "Access token was rejected.")
    except ValueError as exc:
        raise ApiError(401, "invalid_token", "Access token was rejected.") from exc
    return email
