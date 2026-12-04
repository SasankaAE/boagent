"""Encrypted backups kept off Render.

The API service does not run this. A daily job on a machine the operator
controls dumps the database, encrypts the bytes, and deletes ciphertext older
than 30 days.
"""

import base64
import os
from datetime import date
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

RETENTION_DAYS = 30
_PREFIX = "boagent-"
_SUFFIX = ".bin"


def load_backup_key(value: str) -> bytes:
    try:
        key = base64.b64decode(value.strip(), validate=True)
    except Exception as exc:
        raise RuntimeError("Backup encryption key must be 32 bytes") from exc
    if len(key) != 32:
        raise RuntimeError("Backup encryption key must be 32 bytes")
    return key


def encrypt_backup(plaintext: bytes, key: bytes) -> bytes:
    if len(key) != 32:
        raise RuntimeError("Backup encryption key must be 32 bytes")
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, plaintext, None)


def decrypt_backup(payload: bytes, key: bytes) -> bytes:
    if len(key) != 32 or len(payload) < 13:
        raise RuntimeError("Backup encryption key must be 32 bytes")
    nonce, ciphertext = payload[:12], payload[12:]
    return AESGCM(key).decrypt(nonce, ciphertext, None)


def backup_name(day: date) -> str:
    return f"{_PREFIX}{day.isoformat()}{_SUFFIX}"


def expired_backup_names(names: list[str], *, today: date) -> list[str]:
    expired: list[str] = []
    for name in names:
        if not name.startswith(_PREFIX) or not name.endswith(_SUFFIX):
            continue
        try:
            stamp = date.fromisoformat(name[len(_PREFIX) : -len(_SUFFIX)])
        except ValueError:
            continue
        if (today - stamp).days > RETENTION_DAYS:
            expired.append(name)
    return expired


def store_encrypted_backup(directory: Path, plaintext: bytes, key: bytes, *, today: date) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / backup_name(today)
    destination.write_bytes(encrypt_backup(plaintext, key))
    for name in expired_backup_names([path.name for path in directory.iterdir()], today=today):
        (directory / name).unlink()
    return destination
