"""Local Apple Silicon oMLX provider (OpenAI-compatible server + model discovery)."""

from __future__ import annotations

import re
from typing import List, Optional

from ..config import settings
from .base import LLMCallResult, encode_image_base64, estimate_cost_usd, extract_think_tags, redact_secrets
from .http import describe_error, get_client, post_json

_OPENAI_REASONING_MODEL_RE = re.compile(r"^(?:gpt-[5-9]|o[1-9])(?:\b|[-.])")


def openai_uses_reasoning_chat_shape(model_id: str) -> bool:
    """
    True for OpenAI GPT-5/GPT-6 and o-series reasoning models (`gpt-6.2-sol`, `gpt-5.4-mini`,
    `o3`, `o4-mini`): these reject `max_tokens` (requiring `max_completion_tokens`) and reject
    non-default `temperature` while accepting `reasoning_effort`.
    """
    return bool(_OPENAI_REASONING_MODEL_RE.match(model_id.strip().lower()))


async def discover_omlx_models(base_url: Optional[str] = None, api_key: Optional[str] = None) -> dict:
    """Query local oMLX `/v1/models` endpoint to auto-discover loaded Apple Silicon models.

    The stored key goes only to the configured oMLX server: another `base_url` gets no key
    unless the caller passes one.
    """
    configured = settings.omlx_base_url.rstrip("/")
    url = (base_url or configured).rstrip("/")
    key = api_key or (settings.omlx_api_key if url == configured else "")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        resp = await get_client().get(
            f"{url}/models",
            headers=headers,
            timeout=settings.http.discovery_timeout_s,
        )
        resp.raise_for_status()
        payload = resp.json()
        models: List[str] = [m["id"] for m in payload.get("data", []) if "id" in m]
        return {"reachable": True, "base_url": url, "models": models, "error": None}
    except Exception as exc:
        return {"reachable": False, "base_url": url, "models": [], "error": redact_secrets(describe_error(exc), key)}


async def call_openai_compatible(
    base_url: str,
    api_key: str,
    provider: str,
    model_id: str,
    system_prompt: str,
    user_prompt: str,
    image_path: Optional[str] = None,
    temperature: Optional[float] = None,
    max_tokens: Optional[int] = None,
    enable_thinking: Optional[bool] = None,
    effort: Optional[str] = None,
) -> LLMCallResult:
    """Unified async client for oMLX, OpenAI, and OpenRouter OpenAI-compatible endpoints."""
    url = base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    b64_img = encode_image_base64(image_path)
    if b64_img:
        user_content = [
            {"type": "text", "text": user_prompt},
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64_img}"}},
        ]
    else:
        user_content = user_prompt

    token_budget = max_tokens or settings.defaults.model.max_tokens
    body: dict = {
        "model": model_id,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
    }
    if provider == "openai" and openai_uses_reasoning_chat_shape(model_id):
        body["max_completion_tokens"] = token_budget
        if effort:
            body["reasoning_effort"] = effort
    else:
        body["temperature"] = settings.defaults.model.temperature if temperature is None else temperature
        body["max_tokens"] = token_budget
    if provider == "omlx" and enable_thinking is not None:
        body["chat_template_kwargs"] = {"enable_thinking": enable_thinking}

    data, elapsed_s, error = await post_json(url, headers, body, api_key)
    if error:
        return error
    elapsed_ms = int(elapsed_s * 1000)

    choice = (data.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    raw_content = msg.get("content") or ""
    raw_reasoning = msg.get("reasoning_content") or msg.get("reasoning")
    cleaned, thinking = extract_think_tags(raw_content, raw_reasoning)

    usage = data.get("usage") or {}
    in_tok = int(usage.get("prompt_tokens") or 0)
    out_tok = int(usage.get("completion_tokens") or max(1, len(cleaned.split()) * 4 // 3))
    think_tok = int(
        (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
        or (len(thinking.split()) * 4 // 3 if thinking else 0)
    )
    # Use server-reported timings if oMLX/llama.cpp provides them, else wall-clock estimate
    timings = data.get("timings") or {}
    tps = float(timings.get("predicted_per_second") or round(out_tok / elapsed_s, 1))

    return LLMCallResult(
        response_text=cleaned,
        thinking_trace=thinking,
        latency_ms=elapsed_ms,
        tokens_per_sec=round(tps, 1),
        input_tokens=in_tok,
        output_tokens=out_tok,
        thinking_tokens=think_tok,
        cost_usd=estimate_cost_usd(provider, model_id, in_tok, out_tok),
    )
