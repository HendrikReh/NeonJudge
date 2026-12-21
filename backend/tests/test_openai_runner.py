"""Unit tests for OpenAI GPT-5/GPT-6/o-series chat-completion request shaping."""

from __future__ import annotations

import asyncio

from app.runners import omlx
from app.runners.base import estimate_cost_usd


def test_openai_reasoning_chat_shape_detection():
    for mid in ("gpt-6.2-sol", "gpt-6.3-astra", "gpt-5.4-mini", "o3", "o4-mini"):
        assert omlx.openai_uses_reasoning_chat_shape(mid), mid
    for mid in ("gpt-4o", "gpt-4.1", "Qwen4-35B-A3B-4bit", "gemma-4-31B-it-MLX-4bit"):
        assert not omlx.openai_uses_reasoning_chat_shape(mid), mid


def test_call_openai_compatible_uses_max_completion_tokens_for_gpt6_and_omits_temperature(monkeypatch):
    captured = []

    async def fake_post_json(url, headers, body, api_key):
        captured.append((url, body))
        return (
            {
                "choices": [{"message": {"content": '{"verdict":"PASS","reasoning":"ok"}'}}],
                "usage": {
                    "prompt_tokens": 1000,
                    "completion_tokens": 200,
                    "completion_tokens_details": {"reasoning_tokens": 50},
                },
            },
            1.0,
            None,
        )

    monkeypatch.setattr(omlx, "post_json", fake_post_json)

    # GPT-6.2-sol on OpenAI: max_completion_tokens, no temperature, reasoning_effort forwarded
    res_gpt6 = asyncio.run(
        omlx.call_openai_compatible(
            base_url="https://api.openai.com/v1",
            api_key="sk-test",
            provider="openai",
            model_id="gpt-6.2-sol",
            system_prompt="sys",
            user_prompt="usr",
            temperature=0.0,
            max_tokens=4096,
            effort="medium",
        )
    )
    assert res_gpt6.error_message is None
    assert res_gpt6.thinking_tokens == 50
    assert res_gpt6.cost_usd == estimate_cost_usd("openai", "gpt-6.2-sol", 1000, 200)
    _, body_gpt6 = captured[0]
    assert body_gpt6["max_completion_tokens"] == 4096
    assert "max_tokens" not in body_gpt6
    assert "temperature" not in body_gpt6
    assert body_gpt6["reasoning_effort"] == "medium"

    # Legacy gpt-4.1 on OpenAI: keeps max_tokens and temperature
    asyncio.run(
        omlx.call_openai_compatible(
            base_url="https://api.openai.com/v1",
            api_key="sk-test",
            provider="openai",
            model_id="gpt-4.1",
            system_prompt="sys",
            user_prompt="usr",
            temperature=0.2,
            max_tokens=2048,
            effort="medium",
        )
    )
    _, body_legacy = captured[1]
    assert body_legacy["max_tokens"] == 2048
    assert body_legacy["temperature"] == 0.2
    assert "max_completion_tokens" not in body_legacy
    assert "reasoning_effort" not in body_legacy

    # Local oMLX: keeps max_tokens, temperature, and chat_template_kwargs when set
    asyncio.run(
        omlx.call_openai_compatible(
            base_url="http://127.0.0.1:8000/v1",
            api_key="",
            provider="omlx",
            model_id="Qwen4-35B-A3B-4bit",
            system_prompt="sys",
            user_prompt="usr",
            temperature=0.2,
            max_tokens=4096,
            enable_thinking=False,
        )
    )
    _, body_omlx = captured[2]
    assert body_omlx["max_tokens"] == 4096
    assert body_omlx["temperature"] == 0.2
    assert body_omlx["chat_template_kwargs"] == {"enable_thinking": False}
