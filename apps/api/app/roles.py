"""Create boagent_owner and boagent_app as non-superuser roles.

Passwords come from the environment. The local Compose passwords are rejected.
"""

import psycopg
from psycopg import sql
from sqlalchemy.engine.url import make_url

from app.settings import (
    database_url_for_use,
    get_settings,
    production_requested,
    reject_local_role_password,
)


def psycopg_url(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://", 1).replace(
        "postgres://",
        "postgresql://",
        1,
    )


def ensure_login_role(connection: psycopg.Connection, role: str, password: str) -> None:
    cleaned = reject_local_role_password(password)
    exists = connection.execute("select 1 from pg_roles where rolname = %s", (role,)).fetchone()
    verb = sql.SQL("create role") if exists is None else sql.SQL("alter role")
    connection.execute(
        sql.SQL("{} {} nosuperuser nobypassrls login password {}").format(
            verb,
            sql.Identifier(role),
            sql.Literal(cleaned),
        )
    )
    row = connection.execute(
        """
        select rolsuper, rolbypassrls, rolcanlogin
        from pg_roles
        where rolname = %s
        """,
        (role,),
    ).fetchone()
    if row is None or bool(row[0]) or bool(row[1]) or not bool(row[2]):
        raise RuntimeError("Database role must be a login role without superuser or bypassrls")


def grant_application_role(
    connection: psycopg.Connection,
    role: str,
    database: str,
    *,
    create_objects: bool,
) -> None:
    connection.execute(
        sql.SQL("grant connect on database {} to {}").format(
            sql.Identifier(database),
            sql.Identifier(role),
        )
    )
    if create_objects:
        connection.execute(
            sql.SQL("grant create on database {} to {}").format(
                sql.Identifier(database),
                sql.Identifier(role),
            )
        )
        connection.execute(
            sql.SQL("grant usage, create on schema public to {}").format(sql.Identifier(role))
        )
        return
    connection.execute(sql.SQL("grant usage on schema public to {}").format(sql.Identifier(role)))


def ensure_application_roles(
    connection: psycopg.Connection,
    database: str,
    owner_password: str,
    app_password: str,
) -> None:
    ensure_login_role(connection, "boagent_owner", owner_password)
    ensure_login_role(connection, "boagent_app", app_password)
    grant_application_role(connection, "boagent_owner", database, create_objects=True)
    grant_application_role(connection, "boagent_app", database, create_objects=False)


def main() -> None:
    current = get_settings()
    production = production_requested()
    bootstrap = database_url_for_use(current.bootstrap_database_url, production=production)
    owner_password = reject_local_role_password(current.boagent_owner_password)
    app_password = reject_local_role_password(current.boagent_app_password)
    database = make_url(bootstrap).database
    if not database:
        raise RuntimeError("A database URL is required")
    with psycopg.connect(psycopg_url(bootstrap), autocommit=True) as connection:
        ensure_application_roles(connection, database, owner_password, app_password)


if __name__ == "__main__":
    main()
