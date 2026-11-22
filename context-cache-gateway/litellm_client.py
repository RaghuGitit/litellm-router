from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx


@dataclass(frozen=True)
class UpstreamResponse:
    status_code: int
    headers: dict[str, str]
    json_body: Any | None
    text_body: str


class LiteLLMForwardClient:
    def __init__(self, base_url: str, timeout_seconds: float) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = httpx.Timeout(timeout_seconds)

    async def forward_chat_completion(self, virtual_key: str, body: dict[str, Any]) -> UpstreamResponse:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(
                f"{self.base_url}/v1/chat/completions",
                headers={"Authorization": f"Bearer {virtual_key}"},
                json=body,
            )
        try:
            json_body = response.json()
        except ValueError:
            json_body = None
        return UpstreamResponse(
            status_code=response.status_code,
            headers=dict(response.headers),
            json_body=json_body,
            text_body=response.text,
        )
