"""Process settings. Secrets come from the environment, never from the repo."""

import os
from urllib.parse import quote

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine.url import make_url

LOCAL_ROLE_PASSWORDS = frozenset({"boagent_owner", "boagent_app"})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    supabase_url: str = ""
    supabase_jwt_aud: str = "authenticated"
    supabase_publishable_key: str = ""
    database_url: str = ""
    database_url_app: str = ""
    bootstrap_database_url: str = ""
    boagent_owner_password: str = ""
    boagent_app_password: str = ""
    cors_origins: str = "http://localhost:3000"
    admin_api_token: str = ""
    supabase_secret_key: str = ""

    def issuer(self) -> str:
        return f"{self.supabase_url.rstrip('/')}/auth/v1"

    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


def get_settings() -> Settings:
    return Settings()


def require_admin_token(token: str, *, production: bool) -> None:
    cleaned = token.strip()
    if production and cleaned and len(cleaned) < 32:
        raise RuntimeError("ADMIN_API_TOKEN must be at least 32 characters in production")


def production_requested() -> bool:
    if os.environ.get("BOAGENT_ENV", "").lower() == "production":
        return True
    return os.environ.get("RENDER", "").lower() == "true"


def is_local_database_url(url: str) -> bool:
    lowered = url.lower()
    markers = (
        "://boagent_owner:boagent_owner@",
        "://boagent_app:boagent_app@",
        "@localhost",
        "@127.0.0.1",
    )
    return any(marker in lowered for marker in markers)


def database_url_for_use(url: str, *, production: bool) -> str:
    cleaned = url.strip()
    if not cleaned:
        raise RuntimeError("A database URL is required")
    if production and is_local_database_url(cleaned):
        raise RuntimeError("Refusing a local database URL in production")
    return cleaned


def reject_local_role_password(password: str) -> str:
    cleaned = password.strip()
    if not cleaned:
        raise RuntimeError("A database role password is required")
    if cleaned in LOCAL_ROLE_PASSWORDS:
        raise RuntimeError("Refusing a local default database password")
    return cleaned


def role_database_url(bootstrap_url: str, role: str, password: str) -> str:
    """Build a role URL from the admin connection without keeping the admin login."""
    cleaned_password = reject_local_role_password(password)
    parsed = make_url(bootstrap_url.strip())
    if parsed.host is None or parsed.database is None:
        raise RuntimeError("A database URL is required")
    return (
        "postgresql+psycopg://"
        f"{quote(role, safe='')}:{quote(cleaned_password, safe='')}"
        f"@{parsed.host}:{parsed.port or 5432}/{quote(parsed.database, safe='')}"
    )


def owner_database_url(settings: Settings | None = None) -> str:
    current = settings or get_settings()
    production = production_requested()
    if current.database_url.strip():
        return database_url_for_use(current.database_url, production=production)
    return database_url_for_use(
        role_database_url(
            current.bootstrap_database_url,
            "boagent_owner",
            current.boagent_owner_password,
        ),
        production=production,
    )


def app_database_url(settings: Settings | None = None) -> str:
    current = settings or get_settings()
    production = production_requested()
    if current.database_url_app.strip():
        url = database_url_for_use(current.database_url_app, production=production)
    else:
        url = database_url_for_use(
            role_database_url(
                current.bootstrap_database_url,
                "boagent_app",
                current.boagent_app_password,
            ),
            production=production,
        )
    if make_url(url).username != "boagent_app":
        raise RuntimeError("The API process must connect as boagent_app")
    return url


PRIVILEGED_DATABASE_ENV = (
    "BOOTSTRAP_DATABASE_URL",
    "BOAGENT_OWNER_PASSWORD",
    "DATABASE_URL",
)


def assert_api_process_database() -> None:
    """The running API must not be able to log in as the admin or the owner.

    Render gives every env var on a web service to both the pre-deploy command
    and the server. This process therefore refuses to start in production when
    those credentials are present, and the blueprint does not set them.
    """
    if not production_requested():
        return
    present = [name for name in PRIVILEGED_DATABASE_ENV if os.environ.get(name, "").strip()]
    if present:
        raise RuntimeError("The API process must not receive bootstrap or owner database credentials")
    app_database_url()
