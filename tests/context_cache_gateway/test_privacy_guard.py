from __future__ import annotations

from privacy_guard import inspect_cache_admission


def test_privacy_placeholder_rejected_without_logging_matched_value(caplog):
    placeholder = "[[PII_EMAIL_abcdefghijkl]]"

    result = inspect_cache_admission({"messages": [{"content": placeholder}]}, {"choices": []})

    assert not result.allowed
    assert result.reason_code == "privacy_placeholder_detected"
    assert placeholder not in caplog.text


def test_configured_sensitive_marker_rejected_without_logging_matched_value(caplog):
    marker = "DO_NOT_CACHE"

    result = inspect_cache_admission({"messages": [{"content": "hello"}]}, {"choices": [{"text": marker}]}, sensitive_markers=[marker])

    assert not result.allowed
    assert result.reason_code == "sensitive_marker_detected"
    assert marker not in caplog.text


def test_credentials_and_secret_markers_are_rejected_without_logging_value(caplog):
    secret = "sk-abcdefghijklmnopqrstuvwxyz"

    result = inspect_cache_admission({"messages": [{"content": f"token={secret}"}]}, {"choices": []})

    assert not result.allowed
    assert result.reason_code == "secret_marker_detected"
    assert secret not in caplog.text
