import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.db import AppSession
from app.settings import Settings, get_settings


def settings_for_tests() -> Settings:
    current = get_settings()
    return Settings(
        supabase_url="https://example.supabase.co",
        supabase_jwt_aud="authenticated",
        supabase_publishable_key="",
        database_url=current.database_url,
        database_url_app=current.database_url_app,
        cors_origins="http://localhost:3000",
        admin_api_token="",
        supabase_secret_key="",
    )


@pytest.fixture(scope="session")
def migrated() -> None:
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")


@pytest.fixture(scope="session")
def owner_engine(migrated: None) -> Engine:
    del migrated
    return create_engine(settings_for_tests().database_url, pool_pre_ping=True)


@pytest.fixture(scope="session")
def app_engine(migrated: None) -> Engine:
    del migrated
    return create_engine(
        settings_for_tests().database_url_app,
        pool_size=1,
        max_overflow=0,
        pool_pre_ping=True,
    )


@pytest.fixture
def app_session(app_engine: Engine) -> AppSession:
    session = AppSession(bind=app_engine)
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def assert_not_superuser(engine: Engine) -> None:
    with engine.connect() as connection:
        row = connection.execute(
            text(
                """
                select rolsuper, rolbypassrls, current_user
                from pg_roles
                where rolname = current_user
                """
            )
        ).one()
    assert row.rolsuper is False
    assert row.rolbypassrls is False
    assert row.current_user in {"boagent_owner", "boagent_app"}
