from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


def utcnow() -> datetime:
    """Naive UTC timestamps. Stored that way so SQLite and Postgres compare cleanly."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def isoformat_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat(timespec="seconds") + "Z"


def default_config_path() -> str:
    return str(REPO_ROOT / "config" / "platform.yaml")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ORS_",
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "sqlite:///./data/reporting.db"
    session_secret: str = "dev-only-change-me"
    config_path: str = Field(default_factory=default_config_path)
    storage_local_path: str = str(REPO_ROOT / "data" / "objects")
    module_work_root: str = str(REPO_ROOT / "data" / "module_work")
    scientific_modules_root: str = str(REPO_ROOT / "scientific_modules")
    session_days: int = 7
    stub_wait_seconds: int | None = None
    bootstrap_admin_email: str = ""
    bootstrap_admin_password: str = ""
    s3_endpoint_url: str = ""
    s3_bucket: str = "reports"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_region: str = "us-east-1"
    ai_base_url: str = ""
    ai_api_key: str = ""
    cors_origins: str = "http://localhost:5173"
    cookie_secure: bool = False

    @property
    def session_ttl(self) -> timedelta:
        return timedelta(days=self.session_days)

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]
