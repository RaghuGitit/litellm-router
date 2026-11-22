from __future__ import annotations

from authorization import evaluate_cache_eligibility
from identity import TrustedIdentity, identity_from_key_info


def identity(**overrides):
    fields = {
        "key_hash": "hash-key",
        "status": "active",
        "models": ("smart-router",),
    }
    fields.update(overrides)
    return TrustedIdentity(**fields)


def test_scope_selection_prefers_org_project_team_user_key():
    assert identity(organization_id="org", project_id="project", team_id="team", user_id="user").scope_kind == "ORGANIZATION"
    assert identity(project_id="project", team_id="team", user_id="user").scope_kind == "PROJECT"
    assert identity(team_id="team", user_id="user").scope_kind == "TEAM"
    assert identity(user_id="user").scope_kind == "USER"
    assert identity().scope_kind == "KEY"
    assert identity().scope_value == "hash-key"


def test_identity_uses_only_litellm_key_info_fields():
    result = identity_from_key_info(
        {
            "key": "hash-key",
            "info": {
                "status": "active",
                "user_id": "user",
                "team_id": "team",
                "organization_id": "org",
                "project_id": "project",
                "models": ["smart-router"],
                "allowed_routes": ["/v1/chat/completions"],
                "permissions": {},
                "object_permission": None,
            },
        }
    )
    assert result.key_hash == "hash-key"
    assert result.scope_kind == "ORGANIZATION"
    assert result.models == ("smart-router",)


def test_cache_eligibility_allows_only_directly_proven_simple_case():
    result = evaluate_cache_eligibility(
        identity(allowed_routes=("/v1/chat/completions",)),
        route="/v1/chat/completions",
        model="smart-router",
        request_body={"model": "smart-router", "messages": []},
    )
    assert result.eligible is True
    assert result.reason_code == "eligible_direct_key_scope"


def test_cache_eligibility_allows_litellm_all_proxy_models_grant():
    result = evaluate_cache_eligibility(
        identity(models=("all-proxy-models",), allowed_routes=("/v1/chat/completions",)),
        route="/v1/chat/completions",
        model="smart-router",
        request_body={"model": "smart-router", "messages": []},
    )

    assert result.eligible is True
    assert result.reason_code == "eligible_direct_key_scope"


def test_cache_eligibility_rejects_restricted_model_and_route():
    wrong_model = evaluate_cache_eligibility(
        identity(models=("openai-gpt",)),
        route="/v1/chat/completions",
        model="smart-router",
        request_body={"model": "smart-router", "messages": []},
    )
    assert wrong_model.eligible is False
    assert wrong_model.reason_code == "model_authorization_not_proven"

    wrong_route = evaluate_cache_eligibility(
        identity(allowed_routes=("/key/info",)),
        route="/v1/chat/completions",
        model="smart-router",
        request_body={"model": "smart-router", "messages": []},
    )
    assert wrong_route.eligible is False
    assert wrong_route.reason_code == "route_authorization_not_proven"


def test_cache_eligibility_rejects_ambiguous_and_bypass_cases():
    cases = [
        (identity(status="expired"), "key_not_active"),
        (identity(models=()), "model_authorization_not_proven"),
        (identity(models=("smart-*",)), "model_authorization_not_proven"),
        (identity(access_group_ids=("ag-1",)), "ambiguous_access_group_permissions"),
        (identity(object_permission={"models": ["smart-router"]}), "ambiguous_object_permissions"),
        (identity(permissions={"admin": True}), "ambiguous_permissions"),
        (identity(max_budget=1.0), "budget_or_rate_limit_bypass"),
        (identity(rpm_limit=10), "budget_or_rate_limit_bypass"),
    ]
    for candidate, reason in cases:
        result = evaluate_cache_eligibility(
            candidate,
            route="/v1/chat/completions",
            model="smart-router",
            request_body={"model": "smart-router", "messages": []},
        )
        assert result.eligible is False
        assert result.reason_code == reason


def test_cache_eligibility_rejects_unsupported_features():
    stream = evaluate_cache_eligibility(
        identity(),
        route="/v1/chat/completions",
        model="smart-router",
        request_body={"stream": True},
    )
    assert stream.reason_code == "unsupported_streaming"

    tools = evaluate_cache_eligibility(
        identity(),
        route="/v1/chat/completions",
        model="smart-router",
        request_body={"tools": [{"type": "function"}]},
    )
    assert tools.reason_code == "unsupported_tool_calls"
