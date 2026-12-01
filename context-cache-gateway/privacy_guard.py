from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Iterable


PRIVACY_PLACEHOLDER_PATTERN = re.compile(r"\[\[PII_[A-Z0-9_]+_[A-Za-z0-9_-]{12,}\]\]")
SECRET_PATTERN = re.compile(
    r"(?i)("
    r"authorization\s*[:=]\s*bearer\s+[A-Za-z0-9._~+/=-]+"
    r"|api[_-]?key\s*[:=]\s*[A-Za-z0-9._~+/=-]{12,}"
    r"|password\s*[:=]\s*\S+"
    r"|secret\s*[:=]\s*[A-Za-z0-9._~+/=-]{12,}"
    r"|sk-[A-Za-z0-9_-]{12,}"
    r")"
)


@dataclass(frozen=True)
class PrivacyAdmissionResult:
    allowed: bool
    reason_code: str | None = None


def inspect_cache_admission(
    request_body: Any,
    response_body: Any,
    *,
    sensitive_markers: Iterable[str] = (),
) -> PrivacyAdmissionResult:
    serialized = _serialize_for_scan({"request": request_body, "response": response_body})
    if PRIVACY_PLACEHOLDER_PATTERN.search(serialized):
        return PrivacyAdmissionResult(False, "privacy_placeholder_detected")
    if SECRET_PATTERN.search(serialized):
        return PrivacyAdmissionResult(False, "secret_marker_detected")
    for marker in sensitive_markers:
        if marker and marker in serialized:
            return PrivacyAdmissionResult(False, "sensitive_marker_detected")
    return PrivacyAdmissionResult(True)


def _serialize_for_scan(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
