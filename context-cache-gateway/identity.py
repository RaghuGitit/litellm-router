from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping


@dataclass(frozen=True)
class TrustedIdentity:
    key_hash: str
    status: str
    user_id: str | None = None
    team_id: str | None = None
    organization_id: str | None = None
    project_id: str | None = None
    models: tuple[str, ...] = ()
    allowed_routes: tuple[str, ...] = ()
    permissions: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    object_permission: Mapping[str, Any] | None = None
    access_group_ids: tuple[str, ...] = ()
    expires: str | None = None
    blocked: bool | None = None
    max_budget: float | None = None
    budget_limits: tuple[Any, ...] = ()
    model_max_budget: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    rpm_limit: int | None = None
    tpm_limit: int | None = None
    tpd_limit: int | None = None

    @property
    def scope_kind(self) -> str:
        if self.organization_id:
            return "ORGANIZATION"
        if self.project_id:
            return "PROJECT"
        if self.team_id:
            return "TEAM"
        if self.user_id:
            return "USER"
        return "KEY"

    @property
    def scope_value(self) -> str:
        return (
            self.organization_id
            or self.project_id
            or self.team_id
            or self.user_id
            or self.key_hash
        )


def identity_from_key_info(payload: Mapping[str, Any]) -> TrustedIdentity:
    info = payload.get("info")
    if not isinstance(info, Mapping):
        raise ValueError("LiteLLM key info response missing info object")
    key_hash = payload.get("key")
    if not isinstance(key_hash, str) or not key_hash:
        raise ValueError("LiteLLM key info response missing key hash")

    return TrustedIdentity(
        key_hash=key_hash,
        status=_str(info.get("status")) or "",
        user_id=_str(info.get("user_id")),
        team_id=_str(info.get("team_id")),
        organization_id=_str(info.get("organization_id")),
        project_id=_str(info.get("project_id")),
        models=tuple(str(item) for item in info.get("models") or ()),
        allowed_routes=tuple(str(item) for item in info.get("allowed_routes") or ()),
        permissions=MappingProxyType(dict(info.get("permissions") or {})),
        object_permission=_optional_mapping(info.get("object_permission")),
        access_group_ids=tuple(str(item) for item in info.get("access_group_ids") or ()),
        expires=_str(info.get("expires")),
        blocked=info.get("blocked") if isinstance(info.get("blocked"), bool) else None,
        max_budget=info.get("max_budget") if isinstance(info.get("max_budget"), (int, float)) else None,
        budget_limits=tuple(info.get("budget_limits") or ()),
        model_max_budget=MappingProxyType(dict(info.get("model_max_budget") or {})),
        rpm_limit=info.get("rpm_limit") if isinstance(info.get("rpm_limit"), int) else None,
        tpm_limit=info.get("tpm_limit") if isinstance(info.get("tpm_limit"), int) else None,
        tpd_limit=info.get("tpd_limit") if isinstance(info.get("tpd_limit"), int) else None,
    )


def _str(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _optional_mapping(value: Any) -> Mapping[str, Any] | None:
    if not isinstance(value, Mapping) or not value:
        return None
    return MappingProxyType(dict(value))
