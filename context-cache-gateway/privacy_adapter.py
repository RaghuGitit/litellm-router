from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException

from privacy.service import PrivacyService


@dataclass(frozen=True)
class PrivacyRequestContext:
    request_key: int


@dataclass(frozen=True)
class MaskedRequest:
    body: dict[str, Any]
    context: PrivacyRequestContext


class PrivacyAdapter:
    def __init__(self, service: PrivacyService | None = None) -> None:
        self.service = service or PrivacyService()
        self._request_ids = itertools.count(1)

    def mask_chat_completion(self, body: dict[str, Any]) -> MaskedRequest:
        if self.service.policy.reject_streaming and body.get("stream") is True:
            raise HTTPException(status_code=400, detail="Streaming is disabled while privacy protection is enabled")
        messages = body.get("messages")
        if not isinstance(messages, list):
            raise HTTPException(status_code=400, detail="Privacy layer requires chat messages")

        request_key = next(self._request_ids)
        vault = self.service.start_request(request_key)
        try:
            masked = self.service.mask_request_messages(messages, vault)
        except Exception:
            self.service.cleanup(request_key)
            raise

        sanitized = dict(body)
        sanitized["messages"] = masked.messages
        return MaskedRequest(body=sanitized, context=PrivacyRequestContext(request_key=request_key))

    def restore_response(self, response: Any, context: PrivacyRequestContext) -> Any:
        return self.service.restore_response(response, context.request_key)

    def cleanup(self, context: PrivacyRequestContext) -> None:
        self.service.cleanup(context.request_key)
