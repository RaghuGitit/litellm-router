from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from identity import TrustedIdentity

ALL_PROXY_MODELS_GRANT = "all-proxy-models"


@dataclass(frozen=True)
class CacheEligibility:
    eligible: bool
    reason_code: str
    identity: TrustedIdentity


def evaluate_cache_eligibility(
    identity: TrustedIdentity,
    *,
    route: str,
    model: str | None,
    request_body: Mapping[str, Any],
) -> CacheEligibility:
    if identity.status != "active":
        return _deny(identity, "key_not_active")
    if request_body.get("stream") is True:
        return _deny(identity, "unsupported_streaming")
    if "tools" in request_body or "tool_choice" in request_body:
        return _deny(identity, "unsupported_tool_calls")
    if not model:
        return _deny(identity, "missing_model")
    if not _model_is_directly_allowed(identity, model):
        return _deny(identity, "model_authorization_not_proven")
    if not _route_is_directly_allowed(identity, route):
        return _deny(identity, "route_authorization_not_proven")
    if identity.access_group_ids:
        return _deny(identity, "ambiguous_access_group_permissions")
    if identity.object_permission:
        return _deny(identity, "ambiguous_object_permissions")
    if identity.permissions:
        return _deny(identity, "ambiguous_permissions")
    if _has_budget_or_rate_limits(identity):
        return _deny(identity, "budget_or_rate_limit_bypass")
    return CacheEligibility(True, "eligible_direct_key_scope", identity)


def _deny(identity: TrustedIdentity, reason_code: str) -> CacheEligibility:
    return CacheEligibility(False, reason_code, identity)


def _model_is_directly_allowed(identity: TrustedIdentity, model: str) -> bool:
    if not identity.models:
        return False
    if ALL_PROXY_MODELS_GRANT in identity.models:
        return True
    if any("*" in allowed for allowed in identity.models):
        return False
    return model in identity.models


def _route_is_directly_allowed(identity: TrustedIdentity, route: str) -> bool:
    if not identity.allowed_routes:
        return True
    return route in identity.allowed_routes


def _has_budget_or_rate_limits(identity: TrustedIdentity) -> bool:
    return any(
        (
            identity.max_budget is not None,
            bool(identity.budget_limits),
            bool(identity.model_max_budget),
            identity.rpm_limit is not None,
            identity.tpm_limit is not None,
            identity.tpd_limit is not None,
        )
    )
