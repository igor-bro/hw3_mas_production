"""Онбординг tenant: профіль клієнта, політики HITL, ізоляція backlog/RAG/thread."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, field_validator

TENANTS_DIR = Path(__file__).resolve().parent / "tenants"
DEFAULT_TENANT_ID = "demo_home"

AgentRoute = Literal["billing", "tech", "researcher", "general"]
RiskyAction = Literal["open_deposit", "set_device_state", "device_control", "save_report"]


class HitlPolicy(BaseModel):
    """Хто і що може підтверджувати для цього клієнта."""

    operator_role: str = Field(default="owner", description="owner | admin | renter")
    allow_unlock: bool = True
    allow_open_deposit: bool = True
    allow_save_report: bool = True
    max_deposit_uah: float = Field(default=250_000.0, ge=0)


class TenantProfile(BaseModel):
    """Профіль Smart Home OS для одного клієнта (tenant)."""

    tenant_id: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9_-]+$")
    display_name: str
    locale: str = "uk"
    currency: str = "UAH"
    energy_tariff: str = "day_night"
    default_bill_period: str = "2026-08"
    devices: list[str] = Field(default_factory=list)
    allowed_agents: list[AgentRoute] = Field(
        default_factory=lambda: ["billing", "tech", "researcher", "general"]
    )
    hitl: HitlPolicy = Field(default_factory=HitlPolicy)
    rag_notes: list[str] = Field(default_factory=list)
    onboarding_complete: bool = True

    @field_validator("tenant_id")
    @classmethod
    def tenant_id_lower(cls, v: str) -> str:
        return v.strip().lower()


def tenant_config_path(tenant_id: str) -> Path:
    tid = tenant_id.strip().lower()
    yaml_path = TENANTS_DIR / f"{tid}.yaml"
    if yaml_path.exists():
        return yaml_path
    json_path = TENANTS_DIR / f"{tid}.json"
    if json_path.exists():
        return json_path
    raise FileNotFoundError(
        f"Tenant '{tid}' not found. Expected {yaml_path} or {json_path}. "
        f"Copy tenants/_template.yaml → tenants/{tid}.yaml"
    )


def load_tenant(tenant_id: str | None = None) -> TenantProfile:
    """Завантажити профіль tenant з tenants/{id}.yaml або .json."""
    tid = (tenant_id or DEFAULT_TENANT_ID).strip().lower()
    path = tenant_config_path(tid)
    raw = path.read_text(encoding="utf-8")
    data: dict[str, Any]
    if path.suffix == ".json":
        data = json.loads(raw)
    else:
        data = yaml.safe_load(raw) or {}
    if "tenant_id" not in data:
        data["tenant_id"] = tid
    return TenantProfile.model_validate(data)


def list_tenants() -> list[str]:
    if not TENANTS_DIR.exists():
        return []
    ids: list[str] = []
    for p in sorted(TENANTS_DIR.glob("*")):
        if p.name.startswith("_"):
            continue
        if p.suffix in {".yaml", ".json"}:
            ids.append(p.stem)
    return ids


def tenant_data_dir(tenant_id: str) -> Path:
    d = TENANTS_DIR / tenant_id.strip().lower()
    d.mkdir(parents=True, exist_ok=True)
    return d


def tenant_backlog_path(tenant_id: str) -> Path:
    return tenant_data_dir(tenant_id) / "improvement_backlog.json"


def tenant_reports_dir(tenant_id: str) -> Path:
    d = tenant_data_dir(tenant_id) / "reports"
    d.mkdir(parents=True, exist_ok=True)
    return d


def make_thread_id(tenant_id: str, user_id: str, suffix: str = "") -> str:
    """Ізольований thread для SqliteSaver: tenant:user[:suffix]."""
    base = f"{tenant_id.strip().lower()}:{user_id.strip()}"
    return f"{base}:{suffix}" if suffix else base


def tenant_allows_route(profile: TenantProfile, route: str) -> bool:
    if route == "done":
        return True
    return route in profile.allowed_agents


def tenant_allows_risky(
    profile: TenantProfile,
    action: str,
    args: dict[str, Any] | None = None,
) -> tuple[bool, str]:
    """Перевірка політики tenant перед HITL / ризиковою дією."""
    args = args or {}
    hp = profile.hitl

    if action == "set_device_state":
        if not hp.allow_unlock:
            return False, f"TENANT_BLOCKED: unlock/disarm вимкнено для {profile.tenant_id}"
        device_id = str(args.get("device_id", ""))
        act = str(args.get("action", "")).casefold()
        if act in {"unlock", "disarm"} and not hp.allow_unlock:
            return False, f"TENANT_BLOCKED: {act} заборонено політикою tenant"
        if profile.devices and device_id and device_id not in profile.devices:
            return False, (
                f"TENANT_BLOCKED: пристрій '{device_id}' не в onboarding "
                f"({', '.join(profile.devices)})"
            )

    if action == "device_control":
        device_id = str(args.get("device_id", ""))
        if profile.devices and device_id and device_id not in profile.devices:
            return False, f"TENANT_BLOCKED: device '{device_id}' not onboarded"

    if action == "open_deposit":
        if not hp.allow_open_deposit:
            return False, f"TENANT_BLOCKED: депозит вимкнено для {profile.tenant_id}"
        amount = float(args.get("amount") or 0)
        if amount > hp.max_deposit_uah:
            return (
                False,
                f"TENANT_BLOCKED: сума {amount} > max_deposit_uah={hp.max_deposit_uah}",
            )

    if action == "save_report" and not hp.allow_save_report:
        return False, f"TENANT_BLOCKED: save_report вимкнено для {profile.tenant_id}"

    return True, "OK"


def profile_to_state(profile: TenantProfile) -> dict[str, Any]:
    return {
        "tenant_id": profile.tenant_id,
        "tenant_profile": profile.model_dump(),
    }


def onboarding_summary(profile: TenantProfile) -> str:
    hp = profile.hitl
    lines = [
        f"Tenant: {profile.tenant_id} ({profile.display_name})",
        f"  locale={profile.locale} currency={profile.currency} tariff={profile.energy_tariff}",
        f"  devices: {', '.join(profile.devices) or '(all demo)'}",
        f"  agents: {', '.join(profile.allowed_agents)}",
        f"  HITL: role={hp.operator_role} unlock={hp.allow_unlock} "
        f"deposit={hp.allow_open_deposit} report={hp.allow_save_report} "
        f"max_deposit={hp.max_deposit_uah:.0f} UAH",
        f"  thread pattern: {profile.tenant_id}:<user_id>",
        f"  backlog: tenants/{profile.tenant_id}/improvement_backlog.json",
    ]
    if profile.rag_notes:
        lines.append("  RAG notes: " + "; ".join(profile.rag_notes[:3]))
    return "\n".join(lines)
