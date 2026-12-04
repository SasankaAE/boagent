from pathlib import Path

import pytest

from app.settings import database_url_for_use, require_admin_token


def test_alembic_ini_has_no_database_password() -> None:
    text = Path("alembic.ini").read_text(encoding="utf-8")
    assert "boagent_owner" not in text
    assert "boagent_app" not in text
    assert "localhost" not in text
    assert "@" not in text.split("sqlalchemy.url =", 1)[1].splitlines()[0]


def test_empty_database_url_is_rejected() -> None:
    with pytest.raises(RuntimeError, match="required"):
        database_url_for_use("  ", production=False)


def test_production_rejects_local_database_defaults() -> None:
    local = "postgresql+psycopg://boagent_owner:boagent_owner@localhost:5432/boagent"
    with pytest.raises(RuntimeError, match="local database"):
        database_url_for_use(local, production=True)
    assert database_url_for_use(local, production=False) == local


def test_production_rejects_a_short_admin_token() -> None:
    short = "a" * 31
    require_admin_token("", production=True)
    require_admin_token("   ", production=True)
    require_admin_token("a" * 32, production=True)
    require_admin_token(short, production=False)
    with pytest.raises(RuntimeError, match="32 characters"):
        require_admin_token(short, production=True)
    with pytest.raises(RuntimeError, match="32 characters"):
        require_admin_token(f"  {short}  ", production=True)


def test_production_accepts_a_non_local_database_url() -> None:
    remote = "postgresql+psycopg://boagent_owner:secret-from-env@dpg-example.internal:5432/boagent"
    assert database_url_for_use(remote, production=True) == remote
