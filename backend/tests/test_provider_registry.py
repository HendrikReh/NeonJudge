"""One provider dispatch for experiments and the LLM judge (NeonJudge-xn1.5)."""

from unittest.mock import patch

import httpx
import pytest

from app.config import settings
from app.runners.registry import SUPPORTED_PROVIDERS, call_provider


@pytest.fixture
def keys(monkeypatch):
    monkeypatch.setattr(settings, "omlx_base_url", "http://127.0.0.1:8080/v1")
    monkeypatch.setattr(settings, "omlx_api_key", "omlx-key-123456")
    monkeypatch.setattr(settings, "openai_base_url", "https://api.openai.com/v1")
    monkeypatch.setattr(settings, "openai_api_key", "openai-key-123456")
    monkeypatch.setattr(settings, "openrouter_api_key", "openrouter-key-123456")
    monkeypatch.setattr(settings, "anthropic_api_key", "anthropic-key-123456")
    monkeypatch.setattr(settings, "gemini_api_key", "gemini-key-123456")


def _capture():
    calls = []

    async def fake_post(self, url, headers=None, json=None):
        calls.append({"url": url, "headers": headers or {}, "json": json})
        return httpx.Response(200, request=httpx.Request("POST", url), json={})

    return calls, fake_post


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "provider, url_prefix, header, key",
    [
        ("omlx", "http://127.0.0.1:8080/v1/chat/completions", "Authorization", "Bearer omlx-key-123456"),
        ("openai", "https://api.openai.com/v1/chat/completions", "Authorization", "Bearer openai-key-123456"),
        ("openrouter", "https://openrouter.ai/api/v1/chat/completions", "Authorization", "Bearer openrouter-key-123456"),
        ("anthropic", "https://api.anthropic.com/v1/messages", "x-api-key", "anthropic-key-123456"),
        ("gemini", "https://generativelanguage.googleapis.com/v1beta/models/m:generateContent", "x-goog-api-key", "gemini-key-123456"),
    ],
)
async def test_each_provider_routes_to_its_endpoint_with_its_key(keys, provider, url_prefix, header, key):
    calls, fake_post = _capture()
    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        res = await call_provider(
            provider=provider.upper(),  # provider names are case-insensitive
            model_id="m",
            system_prompt="sys",
            user_prompt="usr",
            temperature=0.1,
            max_tokens=321,
        )
    assert res.error_message is None
    assert calls[-1]["url"].startswith(url_prefix)
    assert calls[-1]["headers"][header] == key
    sent = calls[-1]["json"]
    assert sent.get("max_tokens", sent.get("generationConfig", {}).get("maxOutputTokens")) == 321


@pytest.mark.asyncio
async def test_settings_changed_at_runtime_are_used(keys, monkeypatch):
    # POST /api/experiments/providers mutates settings after import.
    monkeypatch.setattr(settings, "openai_base_url", "https://proxy.example/v1")
    calls, fake_post = _capture()
    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        await call_provider("openai", "m", "s", "u", temperature=0.2, max_tokens=10)
    assert calls[-1]["url"] == "https://proxy.example/v1/chat/completions"


@pytest.mark.asyncio
async def test_enable_thinking_only_reaches_omlx(keys):
    calls, fake_post = _capture()
    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        await call_provider("omlx", "m", "s", "u", temperature=0.2, max_tokens=10, enable_thinking=False)
        assert calls[-1]["json"]["chat_template_kwargs"] == {"enable_thinking": False}
        await call_provider("openrouter", "m", "s", "u", temperature=0.2, max_tokens=10, enable_thinking=False)
        assert "chat_template_kwargs" not in calls[-1]["json"]


@pytest.mark.asyncio
async def test_unknown_provider_returns_error_without_network():
    calls, fake_post = _capture()
    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        res = await call_provider("bogus", "m", "s", "u", temperature=0.2, max_tokens=10)
    assert res.error_message == "Unsupported provider: bogus"
    assert calls == []


def test_supported_providers_list():
    assert set(SUPPORTED_PROVIDERS) == {"omlx", "openai", "openrouter", "anthropic", "gemini"}
