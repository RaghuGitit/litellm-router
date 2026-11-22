from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import httpx

from identity import TrustedIdentity, identity_from_key_info

log = logging.getLogger("context-cache-gateway.auth_client")


class AuthenticationUnavailable(Exception):
    pass


@dataclass(frozen=True)
class AuthenticationRejected(Exception):
    status_code: int
    reason: str
    payload: dict[str, Any] | None = None


class LiteLLMAuthClient:
    def __init__(self, base_url: str, timeout_seconds: float) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = httpx.Timeout(timeout_seconds)

    async def validate_virtual_key(self, virtual_key: str) -> TrustedIdentity:
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(
                    f"{self.base_url}/key/info",
                    headers={"Authorization": f"Bearer {virtual_key}"},
                )
        except httpx.HTTPError as exc:
            raise AuthenticationUnavailable("LiteLLM authentication service unavailable") from exc

        payload = _safe_json(response)
        log.debug(
            "key_info_response status_code=%s payload=%s",
            response.status_code,
            _sanitize_key_info_payload(payload),
        )
        if response.status_code != 200:
            raise AuthenticationRejected(
                status_code=response.status_code,
                reason="virtual_key_rejected",
                payload=payload,
            )
        try:
            identity = identity_from_key_info(payload)
        except ValueError as exc:
            raise AuthenticationUnavailable("LiteLLM key info response was invalid") from exc
        if identity.status != "active" or identity.blocked is True:
            raise AuthenticationRejected(
                status_code=401,
                reason="virtual_key_not_active",
                payload={"error": {"message": "Authentication rejected", "type": identity.status}},
            )
        return identity


def _safe_json(response: httpx.Response) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _sanitize_key_info_payload(payload: dict[str, Any]) -> dict[str, Any]:
    info = payload.get("info")
    if not isinstance(info, dict):
        return {
            "has_key": isinstance(payload.get("key"), str) and bool(payload.get("key")),
            "has_info": False,
            "error_type": _error_type(payload),
        }

    permissions = info.get("permissions")
    object_permission = info.get("object_permission")
    access_group_ids = info.get("access_group_ids")
    budget_limits = info.get("budget_limits")
    model_max_budget = info.get("model_max_budget")

    return {
        "has_key": isinstance(payload.get("key"), str) and bool(payload.get("key")),
        "has_info": True,
        "status": info.get("status"),
        "blocked": info.get("blocked") if isinstance(info.get("blocked"), bool) else None,
        "scope_fields_present": {
            "user_id": bool(info.get("user_id")),
            "team_id": bool(info.get("team_id")),
            "organization_id": bool(info.get("organization_id")),
            "project_id": bool(info.get("project_id")),
        },
        "models": list(info.get("models") or ()),
        "allowed_routes": list(info.get("allowed_routes") or ()),
        "permissions_present": bool(permissions),
        "object_permission_present": bool(object_permission),
        "access_group_count": len(access_group_ids) if isinstance(access_group_ids, list) else 0,
        "budget_limits_count": len(budget_limits) if isinstance(budget_limits, list) else 0,
        "model_max_budget_present": bool(model_max_budget),
        "has_max_budget": info.get("max_budget") is not None,
        "has_rpm_limit": info.get("rpm_limit") is not None,
        "has_tpm_limit": info.get("tpm_limit") is not None,
        "has_tpd_limit": info.get("tpd_limit") is not None,
        "expires_present": bool(info.get("expires")),
    }


def _error_type(payload: dict[str, Any]) -> str | None:
    error = payload.get("error")
    if isinstance(error, dict):
        error_type = error.get("type")
        return error_type if isinstance(error_type, str) else None
    return None
