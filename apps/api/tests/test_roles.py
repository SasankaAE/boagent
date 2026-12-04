import os

import psycopg
import pytest
from sqlalchemy.engine.url import make_url

from app.roles import ensure_login_role, psycopg_url
from app.settings import Settings, database_url_for_use, reject_local_role_password, role_database_url


def test_local_role_passwords_are_rejected() -> None:
    with pytest.raises(RuntimeError, match="local default"):
        reject_local_role_password("boagent_owner")
    with pytest.raises(RuntimeError, match="local default"):
        reject_local_role_password(" boagent_app ")
    remote = "postgresql://render_admin:admin-secret@dpg-example.internal:5432/boagent"
    with pytest.raises(RuntimeError, match="local default"):
        role_database_url(remote, "boagent_owner", "boagent_owner")


def test_role_url_drops_the_admin_login() -> None:
    derived = role_database_url(
        "postgresql://render_admin:admin-secret@dpg-example.internal:5432/boagent",
        "boagent_app",
        "generated-password",
    )
    assert derived.startswith("postgresql+psycopg://boagent_app:generated-password@")
    assert "render_admin" not in derived
    assert "admin-secret" not in derived
    assert database_url_for_use(derived, production=True) == derived
    remote_default = "postgresql+psycopg://boagent_owner:boagent_owner@dpg-example.internal:5432/boagent"
    with pytest.raises(RuntimeError, match="local database"):
        database_url_for_use(remote_default, production=True)


def test_missing_parts_do_not_invent_a_local_url() -> None:
    empty = Settings(
        database_url="",
        database_url_app="",
        bootstrap_database_url="",
        boagent_owner_password="",
        boagent_app_password="",
    )
    from app.settings import owner_database_url

    with pytest.raises(RuntimeError, match="required"):
        owner_database_url(empty)


def test_login_role_is_not_a_superuser() -> None:
    owner = make_url(os.environ.get("DATABASE_URL") or _owner_url())
    if owner.host not in {"localhost", "127.0.0.1"}:
        pytest.fail("The role drill runs only against local Postgres")
    role = "boagent_drill_owner"
    admin = owner.set(username="postgres", password="postgres", database="postgres")
    connection = psycopg.connect(psycopg_url(admin.render_as_string(hide_password=False)), autocommit=True)
    try:
        connection.execute(f"drop role if exists {role}")
        ensure_login_role(connection, role, "generated-role-password")
        row = connection.execute(
            """
            select rolsuper, rolbypassrls, rolcanlogin
            from pg_roles
            where rolname = %s
            """,
            (role,),
        ).fetchone()
        assert row is not None
        assert bool(row[0]) is False
        assert bool(row[1]) is False
        assert bool(row[2]) is True
    finally:
        connection.execute(f"drop role if exists {role}")
        connection.close()


def _owner_url() -> str:
    from app.settings import get_settings

    return get_settings().database_url
