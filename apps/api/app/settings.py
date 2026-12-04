"""Process settings. Secrets come from the environment, never from the repo."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    supabase_url: str = ""
    supabase_jwt_aud: str = "authenticated"
    database_url: str = ""
    database_url_app: str = ""
    cors_origins: str = "http://localhost:3000"
    admin_api_token: str = ""
    supabase_secret_key: str = ""

    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


def get_settings() -> Settings:
    return Settings()
