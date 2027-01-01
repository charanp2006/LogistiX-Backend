from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_prefix="LOGISTIX_", extra="ignore"
    )

    environment: Literal["local", "test", "staging", "production"] = "local"
    database_url: SecretStr | None = None

    local_path: str = "logistix.local.sqlite"
    supabase_url: str = ""
    publishable_key: str = ""


settings = Settings()
