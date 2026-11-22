from __future__ import annotations

import asyncio

import pytest
from fastapi import HTTPException

from privacy_adapter import PrivacyAdapter


def test_privacy_masks_restores_and_cleans_up():
    adapter = PrivacyAdapter()
    masked = adapter.mask_chat_completion(
        {"model": "smart-router", "messages": [{"role": "user", "content": "Email alice@example.com"}]}
    )
    text = masked.body["messages"][0]["content"]
    assert "alice@example.com" not in text
    restored = adapter.restore_response(
        {"choices": [{"message": {"content": f"Send to {text}"}}]},
        masked.context,
    )
    assert "alice@example.com" in restored["choices"][0]["message"]["content"]
    adapter.cleanup(masked.context)
    assert adapter.service.vault.get(masked.context.request_key) is None


def test_concurrent_requests_are_isolated():
    adapter = PrivacyAdapter()

    async def one(email: str):
        masked = adapter.mask_chat_completion(
            {"model": "smart-router", "messages": [{"role": "user", "content": f"Email {email}"}]}
        )
        try:
            restored = adapter.restore_response(
                {"choices": [{"message": {"content": masked.body["messages"][0]["content"]}}]},
                masked.context,
            )
            return restored["choices"][0]["message"]["content"]
        finally:
            adapter.cleanup(masked.context)

    async def run():
        return await asyncio.gather(one("alice@example.com"), one("bob@example.com"))

    alice, bob = asyncio.run(run())
    assert "alice@example.com" in alice
    assert "bob@example.com" in bob


def test_streaming_rejected_by_policy():
    adapter = PrivacyAdapter()
    with pytest.raises(HTTPException) as exc:
        adapter.mask_chat_completion({"stream": True, "messages": [{"role": "user", "content": "hi"}]})
    assert exc.value.status_code == 400


def test_cleanup_on_masking_exception(monkeypatch):
    adapter = PrivacyAdapter()

    def boom(messages, vault):
        raise RuntimeError("synthetic")

    monkeypatch.setattr(adapter.service, "mask_request_messages", boom)
    with pytest.raises(RuntimeError):
        adapter.mask_chat_completion({"messages": [{"role": "user", "content": "alice@example.com"}]})
    assert adapter.service.vault._vaults == {}


def test_cleanup_on_cancellation_style_finally():
    adapter = PrivacyAdapter()

    async def worker():
        masked = adapter.mask_chat_completion(
            {"model": "smart-router", "messages": [{"role": "user", "content": "alice@example.com"}]}
        )
        try:
            await asyncio.sleep(10)
        finally:
            adapter.cleanup(masked.context)
        return masked.context.request_key

    async def run():
        task = asyncio.create_task(worker())
        await asyncio.sleep(0)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    asyncio.run(run())
    assert adapter.service.vault._vaults == {}
