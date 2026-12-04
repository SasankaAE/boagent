import pytest

from app.settings import Settings, assert_api_process_database, app_database_url


def test_production_api_refuses_bootstrap_and_owner_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOAGENT_ENV", "production")
    monkeypatch.setenv(
        "DATABASE_URL_APP",
        "postgresql+psycopg://boagent_app:generated-password@dpg-example.internal:5432/boagent",
    )
    monkeypatch.setenv(
        "BOOTSTRAP_DATABASE_URL",
        "postgresql://postgres:admin-secret@dpg-example.internal:5432/boagent",
    )
    with pytest.raises(RuntimeError, match="must not receive"):
        assert_api_process_database()

    monkeypatch.delenv("BOOTSTRAP_DATABASE_URL")
    monkeypatch.setenv("BOAGENT_OWNER_PASSWORD", "generated-owner-password")
    with pytest.raises(RuntimeError, match="must not receive"):
        assert_api_process_database()

    monkeypatch.delenv("BOAGENT_OWNER_PASSWORD")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://boagent_owner:generated-owner-password@dpg-example.internal:5432/boagent",
    )
    with pytest.raises(RuntimeError, match="must not receive"):
        assert_api_process_database()


def test_production_api_accepts_only_the_app_role(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOAGENT_ENV", "production")
    monkeypatch.delenv("BOOTSTRAP_DATABASE_URL", raising=False)
    monkeypatch.delenv("BOAGENT_OWNER_PASSWORD", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv(
        "DATABASE_URL_APP",
        "postgresql+psycopg://boagent_owner:generated-owner-password@dpg-example.internal:5432/boagent",
    )
    with pytest.raises(RuntimeError, match="boagent_app"):
        assert_api_process_database()

    monkeypatch.setenv(
        "DATABASE_URL_APP",
        "postgresql+psycopg://boagent_app:generated-password@dpg-example.internal:5432/boagent",
    )
    assert_api_process_database()
    assert app_database_url(Settings(
        database_url_app="postgresql+psycopg://boagent_app:generated-password@dpg-example.internal:5432/boagent",
    )).startswith("postgresql+psycopg://boagent_app:")
