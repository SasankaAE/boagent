"""Process settings. Secrets come from the environment, never from the repo."""

import os

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    supabase_url: str = ""
    supabase_jwt_aud: str = "authenticated"
    supabase_publishable_key: str = ""
    database_url: str = ""
    database_url_app: str = ""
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
