from __future__ import annotations

"""Load platform.yaml and copy catalog and role rows into the database."""

from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from platform_core.errors import PlatformError
from platform_core.models import Role, Service
from platform_core.permissions import PERMISSIONS


class Features(BaseModel):
    checkout: str
    clinical_use_banner: bool = True
    genetic_counseling: bool = True
    ai_assistant: bool = True

    @field_validator("checkout")
    @classmethod
    def checkout_mode(cls, value: str) -> str:
        if value not in {"off", "demo", "provider"}:
            raise ValueError("checkout must be off, demo, or provider")
        return value


class StorageConfig(BaseModel):
    backend: str
    upload_mode: str
    max_upload_mb: int = Field(gt=0)
    retention_days: int = Field(gt=0)
    quota_gb_per_owner: float = Field(gt=0)

    @field_validator("backend")
    @classmethod
    def backend_name(cls, value: str) -> str:
        if value not in {"local", "minio", "s3"}:
            raise ValueError("storage.backend must be local, minio, or s3")
        return value

    @field_validator("upload_mode")
    @classmethod
    def upload_mode_name(cls, value: str) -> str:
        if value not in {"proxy", "presigned"}:
            raise ValueError("storage.upload_mode must be proxy or presigned")
        return value


class VcfInputKindConfig(BaseModel):
    genome_builds: list[str] = Field(min_length=1)
    panels: list[str] = Field(min_length=1)

    @field_validator("genome_builds", "panels")
    @classmethod
    def non_empty_codes(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value if str(item).strip()]
        if not cleaned:
            raise ValueError("must list at least one value")
        if len(cleaned) != len(set(cleaned)):
            raise ValueError("values must be unique")
        return cleaned


class InputKinds(BaseModel):
    vcf_single_sample: VcfInputKindConfig


class WorkerPool(BaseModel):
    name: str
    services: list[str]
    concurrency: int = Field(gt=0)


class Workers(BaseModel):
    pools: list[WorkerPool]


class ServiceConfig(BaseModel):
    code: str
    enabled: bool = True
    display_name: str
    description: str = ""
    price: int = Field(ge=0)
    estimated_minutes: int = Field(gt=0)
    executor: str
    input: str
    ai: bool = False
    actions: list[str] = Field(default_factory=list)

    @field_validator("executor")
    @classmethod
    def executor_name(cls, value: str) -> str:
        if value not in {"stub", "pipeline"}:
            raise ValueError("executor must be stub or pipeline")
        return value

    @field_validator("input")
    @classmethod
    def input_name(cls, value: str) -> str:
        if value != "vcf_single_sample":
            raise ValueError("input must be vcf_single_sample in this version")
        return value


class RoleConfig(BaseModel):
    code: str
    account_type: str | None = None
    permissions: list[str]

    @field_validator("account_type")
    @classmethod
    def account(cls, value: str | None) -> str | None:
        if value is not None and value not in {"public", "business"}:
            raise ValueError("role account_type must be public, business, or omitted")
        return value

    @field_validator("permissions")
    @classmethod
    def known_permissions(cls, value: list[str]) -> list[str]:
        unknown = sorted(set(value) - PERMISSIONS)
        if unknown:
            raise ValueError(f"unknown permissions: {', '.join(unknown)}")
        return value


class AIConfig(BaseModel):
    enabled: bool = True
    provider: str = "stub"
    model: str = ""
    surfaces: list[str] = Field(default_factory=lambda: ["report"])
    disclaimer: str

    @field_validator("provider")
    @classmethod
    def provider_name(cls, value: str) -> str:
        if value not in {"stub", "openai_compatible"}:
            raise ValueError("ai.provider must be stub or openai_compatible")
        return value


class ConsumerAppDelivery(BaseModel):
    """Public Welcome links for the end-customer app (not the partner web portal)."""

    label: str = "Customer app"
    landing_url: str = ""
    ios_url: str = ""
    android_url: str = ""


class DeliveryConfig(BaseModel):
    """How reports reach people: partner web ops vs customer app."""

    partner_contact_email: str = ""
    partner_contact_note: str = (
        "Business partners can contact our team to collaborate and request portal access."
    )
    consumer_app: ConsumerAppDelivery = Field(default_factory=ConsumerAppDelivery)


class PlatformConfig(BaseModel):
    features: Features
    storage: StorageConfig
    input_kinds: InputKinds
    workers: Workers
    services: list[ServiceConfig]
    roles: list[RoleConfig]
    ai: AIConfig
    delivery: DeliveryConfig = Field(default_factory=DeliveryConfig)

    @field_validator("services")
    @classmethod
    def unique_services(cls, value: list[ServiceConfig]) -> list[ServiceConfig]:
        codes = [item.code for item in value]
        if len(codes) != len(set(codes)):
            raise ValueError("service codes must be unique")
        return value

    @field_validator("roles")
    @classmethod
    def unique_roles(cls, value: list[RoleConfig]) -> list[RoleConfig]:
        codes = [item.code for item in value]
        if len(codes) != len(set(codes)):
            raise ValueError("role codes must be unique")
        return value

    def pool(self, name: str) -> WorkerPool:
        for item in self.workers.pools:
            if item.name == name:
                return item
        known = ", ".join(item.name for item in self.workers.pools) or "(none)"
        raise PlatformError(500, f"Worker pool '{name}' is not in the config. Known pools: {known}.")


def load_platform_config(path: str) -> PlatformConfig:
    file = Path(path)
    if not file.is_file():
        raise PlatformError(500, f"Config file was not found at {file}.")
    raw = yaml.safe_load(file.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise PlatformError(500, "Config file must be a mapping.")
    try:
        return PlatformConfig.model_validate(raw)
    except Exception as exc:
        raise PlatformError(500, f"Config file is invalid: {exc}") from exc


def sync_config(db: Session, config: PlatformConfig) -> None:
    """Copy services and roles from the file. Users, cases, and reports stay."""
    seen_services: set[str] = set()
    for item in config.services:
        seen_services.add(item.code)
        row = db.get(Service, item.code)
        if row is None:
            row = Service(code=item.code)
            db.add(row)
        row.display_name = item.display_name
        row.price = item.price
        row.estimated_minutes = item.estimated_minutes
        row.executor = item.executor
        row.input_kind = item.input
        row.ai_enabled = item.ai
        row.actions = list(item.actions)
        row.enabled = item.enabled
        row.active_in_config = True

    for row in db.scalars(select(Service)).all():
        if row.code not in seen_services:
            row.active_in_config = False
            row.enabled = False

    seen_roles: set[str] = set()
    for item in config.roles:
        seen_roles.add(item.code)
        row = db.scalar(select(Role).where(Role.code == item.code))
        if row is None:
            row = Role(code=item.code, permissions=[])
            db.add(row)
        row.account_type = item.account_type
        row.permissions = list(item.permissions)
        row.active = True

    for row in db.scalars(select(Role)).all():
        if row.code not in seen_roles:
            row.active = False
    db.flush()
