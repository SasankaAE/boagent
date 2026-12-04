from datetime import date
from pathlib import Path

from app.offsite_backup import (
    RETENTION_DAYS,
    decrypt_backup,
    encrypt_backup,
    expired_backup_names,
    load_backup_key,
    store_encrypted_backup,
)


def test_backup_round_trip_and_thirty_day_retention(tmp_path: Path) -> None:
    key = load_backup_key("AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=")
    blob = encrypt_backup(b"ledger-dump", key)
    assert decrypt_backup(blob, key) == b"ledger-dump"
    assert blob != b"ledger-dump"

    today = date(2026, 12, 4)
    old = today.fromordinal(today.toordinal() - (RETENTION_DAYS + 1))
    kept = today.fromordinal(today.toordinal() - RETENTION_DAYS)
    names = [
        f"boagent-{old.isoformat()}.bin",
        f"boagent-{kept.isoformat()}.bin",
        f"notes.txt",
    ]
    assert expired_backup_names(names, today=today) == [f"boagent-{old.isoformat()}.bin"]

    directory = tmp_path / "backups"
    directory.mkdir()
    (directory / names[0]).write_bytes(b"old-ciphertext")
    (directory / names[1]).write_bytes(b"kept-ciphertext")
    store_encrypted_backup(directory, b"today", key, today=today)
    written = {path.name for path in directory.iterdir()}
    assert f"boagent-{today.isoformat()}.bin" in written
    assert names[0] not in written
    assert names[1] in written
    assert decrypt_backup((directory / f"boagent-{today.isoformat()}.bin").read_bytes(), key) == b"today"
