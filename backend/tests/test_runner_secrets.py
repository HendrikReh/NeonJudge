"""API keys must never reach request URLs or persisted error messages (NeonJudge-xn1.2)."""

from unittest.mock import patch

import httpx
import pytest

from app.runners.hyperscalers import call_anthropic, call_gemini
from app.runners.omlx import call_openai_compatible

SECRET = "sk-test-SECRET-1234567890"


@pytest.mark.asyncio
async def test_gemini_sends_key_in_header_and_error_omits_it():
    captured = {}

    async def fake_post(self, url, headers=None, json=None):
        captured["url"] = url
        captured["headers"] = headers or {}
        return httpx.Response(400, request=httpx.Request("POST", url), json={"error": {"message": "bad"}})

    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        res = await call_gemini(
            api_key=SECRET, model_id="gemini-2.5-flash", system_prompt="sys", user_prompt="usr"
        )

    assert SECRET not in captured["url"]
    assert "key=" not in captured["url"]
    assert captured["headers"].get("x-goog-api-key") == SECRET
    assert res.error_message
    assert SECRET not in res.error_message


def _raise_with_secret(exc_factory):
    async def fake_post(self, url, headers=None, json=None):
        raise exc_factory(f"connection failed for {url}?key={SECRET} (token {SECRET})")

    return fake_post


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "call",
    [
        lambda: call_gemini(api_key=SECRET, model_id="m", system_prompt="s", user_prompt="u"),
        lambda: call_anthropic(api_key=SECRET, model_id="m", system_prompt="s", user_prompt="u"),
        lambda: call_openai_compatible(
            base_url="https://api.openai.com/v1",
            api_key=SECRET,
            provider="openai",
            model_id="m",
            system_prompt="s",
            user_prompt="u",
        ),
    ],
    ids=["gemini", "anthropic", "openai_compatible"],
)
async def test_transport_errors_never_echo_the_api_key(call):
    with patch.object(httpx.AsyncClient, "post", new=_raise_with_secret(httpx.ConnectError)):
        res = await call()
    assert res.error_message
    assert SECRET not in res.error_message
    assert "key=" not in res.error_message or "key=***" in res.error_message


@pytest.mark.asyncio
async def test_openai_compatible_http_error_detail_is_redacted():
    async def fake_post(self, url, headers=None, json=None):
        return httpx.Response(
            401,
            request=httpx.Request("POST", url),
            json={"error": {"message": f"Incorrect API key provided: {SECRET}"}},
        )

    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        res = await call_openai_compatible(
            base_url="https://api.openai.com/v1",
            api_key=SECRET,
            provider="openai",
            model_id="gpt-4o",
            system_prompt="s",
            user_prompt="u",
        )
    assert res.error_message.startswith("HTTP 401:")
    assert SECRET not in res.error_message
