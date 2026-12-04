"""Local EC key used only by tests. This is not a project secret."""

import json
import time
from typing import Any
from uuid import UUID, uuid4

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm

_PRIVATE = ec.generate_private_key(ec.SECP256R1())
KID = "test-ec"
ISSUER = "https://example.supabase.co/auth/v1"
AUDIENCE = "authenticated"


def public_jwk() -> dict[str, Any]:
    algorithm = ECAlgorithm(ECAlgorithm.SHA256)
    data = json.loads(algorithm.to_jwk(_PRIVATE.public_key()))
    data["kid"] = KID
    data["alg"] = "ES256"
    data["use"] = "sig"
    return data


def sign(
    *,
    subject: UUID | str | None = None,
    issuer: str = ISSUER,
    audience: str | None = AUDIENCE,
    exp: int | None = None,
    include_exp: bool = True,
    algorithm: str = "ES256",
    kid: str | None = KID,
) -> str:
    payload: dict[str, object] = {"iss": issuer, "role": "authenticated"}
    if audience is not None:
        payload["aud"] = audience
    if subject is None:
        payload["sub"] = str(uuid4())
    else:
        payload["sub"] = str(subject)
    if include_exp:
        payload["exp"] = int(time.time()) + 600 if exp is None else exp
    headers: dict[str, object] = {"alg": algorithm}
    if kid is not None:
        headers["kid"] = kid
    key: object = _PRIVATE
    if algorithm == "HS256":
        key = "test-only-hmac-key-32-bytes-long"
    return jwt.encode(payload, key, algorithm=algorithm, headers=headers)  # type: ignore[arg-type]


def unsigned(payload: dict[str, object]) -> str:
    header = jwt.utils.base64url_encode(json.dumps({"alg": "none", "typ": "JWT"}).encode()).decode()
    body = jwt.utils.base64url_encode(json.dumps(payload).encode()).decode()
    return f"{header}.{body}."
