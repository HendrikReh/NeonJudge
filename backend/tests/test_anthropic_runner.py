"""Anthropic request shape and pricing for current and legacy Claude model ids."""

from unittest.mock import patch

import httpx
import pytest

from app.runners.base import estimate_cost_usd
from app.runners.hyperscalers import anthropic_uses_adaptive_thinking, call_anthropic


@pytest.mark.parametrize(
    "model_id, modern",
    [
        ("claude-opus-5-5", True),
        ("claude-sonnet-5-5", True),
        ("claude-haiku-5-5", True),
        ("claude-fable-5-2", True),
        ("claude-opus-4-8", True),
        ("claude-opus-4-7", True),
        ("claude-opus-4-6", False),
        ("claude-sonnet-4-20250514", False),
        ("claude-3-7-sonnet-20250219", False),
        ("some-other-model", False),
    ],
)
def test_adaptive_thinking_model_detection(model_id, modern):
    assert anthropic_uses_adaptive_thinking(model_id) is modern


def _capture(response_json):
    captured = {}

    async def fake_post(self, url, headers=None, json=None):
        captured["body"] = json
        return httpx.Response(200, request=httpx.Request("POST", url), json=response_json)

    return captured, fake_post


_OK = {
    "content": [
        {"type": "thinking", "thinking": "Count the pips first.", "signature": "x"},
        {"type": "text", "text": "Play 13/7 8/7."},
    ],
    "stop_reason": "end_turn",
    "usage": {"input_tokens": 1000, "output_tokens": 500},
}


@pytest.mark.asyncio
async def test_current_models_send_adaptive_thinking_and_no_temperature():
    captured, fake_post = _capture(_OK)
    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        res = await call_anthropic(api_key="k" * 12, model_id="claude-opus-5-5", system_prompt="s", user_prompt="u")

    assert "temperature" not in captured["body"]
    assert captured["body"]["thinking"] == {"type": "adaptive", "display": "summarized"}
    assert res.response_text == "Play 13/7 8/7."
    assert res.thinking_trace == "Count the pips first."
    assert res.cost_usd == pytest.approx(1000 / 1e6 * 4.0 + 500 / 1e6 * 20.0)


@pytest.mark.asyncio
async def test_legacy_models_keep_temperature_and_no_thinking():
    captured, fake_post = _capture(_OK)
    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        await call_anthropic(
            api_key="k" * 12, model_id="claude-sonnet-4-20250514", system_prompt="s", user_prompt="u", temperature=0.3
        )

    assert captured["body"]["temperature"] == 0.3
    assert "thinking" not in captured["body"]


@pytest.mark.asyncio
async def test_refusal_is_reported_as_an_error():
    _, fake_post = _capture(
        {"content": [], "stop_reason": "refusal", "stop_details": {"type": "refusal", "category": "cyber"}, "usage": {}}
    )
    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        res = await call_anthropic(api_key="k" * 12, model_id="claude-opus-5-5", system_prompt="s", user_prompt="u")

    assert res.response_text == ""
    assert "refusal" in res.error_message and "cyber" in res.error_message


def test_pricing_prefers_the_most_specific_model_rate():
    # 1M in + 1M out
    assert estimate_cost_usd("anthropic", "claude-opus-4-8", 10**6, 10**6) == pytest.approx(30.0)
    assert estimate_cost_usd("anthropic", "claude-opus-4-20250514", 10**6, 10**6) == pytest.approx(90.0)
    assert estimate_cost_usd("anthropic", "claude-opus-4-5-20251101", 10**6, 10**6) == pytest.approx(30.0)
    assert estimate_cost_usd("anthropic", "claude-fable-5-1", 10**6, 10**6) == pytest.approx(60.0)
    assert estimate_cost_usd("anthropic", "claude-mythos-5-2", 10**6, 10**6) == pytest.approx(48.0)
    assert estimate_cost_usd("anthropic", "claude-opus-5-6", 10**6, 10**6) == pytest.approx(24.0)
    assert estimate_cost_usd("anthropic", "claude-sonnet-5-5", 10**6, 10**6) == pytest.approx(12.0)
    assert estimate_cost_usd("anthropic", "claude-haiku-5-5", 10**6, 10**6) == pytest.approx(0.6)


@pytest.mark.asyncio
async def test_effort_is_sent_as_output_config():
    captured, fake_post = _capture(_OK)
    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        await call_anthropic(
            api_key="k" * 12, model_id="claude-sonnet-5-5", system_prompt="s", user_prompt="u", effort="high"
        )
    assert captured["body"]["output_config"] == {"effort": "high"}


def test_effort_is_part_of_the_run_label():
    import json

    from app.db.models import ExperimentRun

    run = ExperimentRun(model_id="claude-opus-5-5", params_json=json.dumps({"effort": "high"}))
    assert run.effort == "high"
    assert run.model_label == "claude-opus-5-5 · effort high"
    assert ExperimentRun(model_id="claude-opus-5-5", params_json="{}").model_label == "claude-opus-5-5"
