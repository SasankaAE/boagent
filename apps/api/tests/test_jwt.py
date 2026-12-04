import time
from uuid import uuid4

import pytest

from app.auth import JwksCache, TokenError, verify_access_token
from tests.jwt_keys import AUDIENCE, ISSUER, public_jwk, sign, unsigned


def cache() -> JwksCache:
    stored = JwksCache(lambda: [public_jwk()])
    stored.install([public_jwk()])
    return stored


def verify(token: str, keys: JwksCache | None = None) -> None:
    verify_access_token(
        token,
        issuer=ISSUER,
        audience=AUDIENCE,
        jwks=keys or cache(),
    )


def test_valid_es256_token_returns_subject() -> None:
    subject = uuid4()
    user_id = verify_access_token(
        sign(subject=subject),
        issuer=ISSUER,
        audience=AUDIENCE,
        jwks=cache(),
    )
    assert user_id == subject


def test_token_within_clock_skew_is_accepted() -> None:
    verify(sign(exp=int(time.time()) - 30))


@pytest.mark.parametrize(
    "token",
    [
        sign(exp=int(time.time()) - 120),
        sign(include_exp=False),
        sign(issuer="https://wrong.example/auth/v1"),
        sign(audience="anon"),
        unsigned({"sub": str(uuid4()), "iss": ISSUER, "aud": AUDIENCE, "exp": int(time.time()) + 60}),
        sign(algorithm="HS256"),
        sign(subject="not-a-uuid"),
    ],
)
def test_rejected_tokens(token: str) -> None:
    with pytest.raises(TokenError):
        verify(token)


def test_failed_jwks_refresh_keeps_the_last_good_key() -> None:
    calls = {"count": 0}

    def fetcher() -> list[dict[str, object]]:
        calls["count"] += 1
        if calls["count"] == 1:
            return [public_jwk()]
        raise RuntimeError("jwks unavailable")

    stored = JwksCache(fetcher)
    stored._fetched_at = 0  # noqa: SLF001
    verify_access_token(sign(), issuer=ISSUER, audience=AUDIENCE, jwks=stored)
    stored._fetched_at = 0  # noqa: SLF001
    verify_access_token(sign(), issuer=ISSUER, audience=AUDIENCE, jwks=stored)
    assert calls["count"] == 2
