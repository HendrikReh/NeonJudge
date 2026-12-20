"""Anthropic Messages API and Google Gemini API async runners."""

from __future__ import annotations

import re
from typing import Optional

from ..config import settings
from .base import LLMCallResult, encode_image_base64, estimate_cost_usd, extract_think_tags
from .http import post_json

_CLAUDE_VERSION_RE = re.compile(r"claude-(opus|sonnet|haiku|fable|mythos)-(\d+)(?:-(\d{1,2}))?(?!\d)")


def anthropic_uses_adaptive_thinking(model_id: str) -> bool:
    """
    True for Claude 4.7+ and 5.x models: they reject temperature/top_p/top_k and take
    adaptive thinking. Older ids ("claude-sonnet-4-20250514", "claude-3-7-sonnet-...")
    keep the legacy sampling request shape.
    """
    m = _CLAUDE_VERSION_RE.search(model_id.lower())
    if not m:
        return False
    family, major, minor = m.group(1), int(m.group(2)), int(m.group(3) or 0)
    if family in ("fable", "mythos"):
        return True
    return major >= 5 or (major == 4 and minor >= 7)


async def call_anthropic(
    api_key: str,
    model_id: str,
    system_prompt: str,
    user_prompt: str,
    image_path: Optional[str] = None,
    temperature: Optional[float] = None,
    max_tokens: Optional[int] = None,
    effort: Optional[str] = None,
) -> LLMCallResult:
    if not api_key:
        return LLMCallResult(response_text="", error_message="Anthropic API key is not configured.")

    b64_img = encode_image_base64(image_path)
    content = []
    if b64_img:
        content.append({
            "type": "image",
            "source": {"type": "base64", "media_type": "image/png", "data": b64_img},
        })
    content.append({"type": "text", "text": user_prompt})

    defaults = settings.defaults.model
    body = {
        "model": model_id,
        "max_tokens": max_tokens or defaults.max_tokens,
        "system": system_prompt,
        "messages": [{"role": "user", "content": content}],
    }
    if anthropic_uses_adaptive_thinking(model_id):
        # Sampling parameters return 400 on these models; depth follows `effort` (model default when unset).
        body["thinking"] = {"type": "adaptive", "display": "summarized"}
        if effort:
            body["output_config"] = {"effort": effort}
    else:
        body["temperature"] = defaults.temperature if temperature is None else temperature
    headers = {
        "x-api-key": api_key,
        "anthropic-version": settings.anthropic_api_version,
        "content-type": "application/json",
    }

    url = settings.anthropic_base_url.rstrip("/") + "/v1/messages"
    data, elapsed_s, error = await post_json(url, headers, body, api_key)
    if error:
        return error
    if data.get("stop_reason") == "refusal":
        category = (data.get("stop_details") or {}).get("category")
        return LLMCallResult(
            response_text="",
            latency_ms=int(elapsed_s * 1000),
            error_message=f"Model declined the request (stop_reason=refusal, category={category}).",
        )
    text_parts = []
    think_parts = []
    for block in data.get("content", []):
        if block.get("type") == "thinking":
            think_parts.append(block.get("thinking", ""))
        elif block.get("type") == "text":
            text_parts.append(block.get("text", ""))

    cleaned, thinking = extract_think_tags("\n".join(text_parts), "\n".join(think_parts) or None)
    usage = data.get("usage") or {}
    in_tok = int(usage.get("input_tokens") or 0)
    out_tok = int(usage.get("output_tokens") or 0)
    return LLMCallResult(
        response_text=cleaned,
        thinking_trace=thinking,
        latency_ms=int(elapsed_s * 1000),
        tokens_per_sec=round(out_tok / elapsed_s, 1),
        input_tokens=in_tok,
        output_tokens=out_tok,
        cost_usd=estimate_cost_usd("anthropic", model_id, in_tok, out_tok),
    )


async def call_gemini(
    api_key: str,
    model_id: str,
    system_prompt: str,
    user_prompt: str,
    image_path: Optional[str] = None,
    temperature: Optional[float] = None,
    max_tokens: Optional[int] = None,
) -> LLMCallResult:
    if not api_key:
        return LLMCallResult(response_text="", error_message="Google Gemini API key is not configured.")

    parts = [{"text": user_prompt}]
    b64_img = encode_image_base64(image_path)
    if b64_img:
        parts.append({"inline_data": {"mime_type": "image/png", "data": b64_img}})

    # Key goes in a header, never the URL: httpx error text includes the full URL.
    url = f"{settings.gemini_base_url.rstrip('/')}/models/{model_id}:generateContent"
    headers = {"x-goog-api-key": api_key, "content-type": "application/json"}
    defaults = settings.defaults.model
    body = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "temperature": defaults.temperature if temperature is None else temperature,
            "maxOutputTokens": max_tokens or defaults.max_tokens,
        },
    }

    data, elapsed_s, error = await post_json(url, headers, body, api_key)
    if error:
        return error
    cand = (data.get("candidates") or [{}])[0]
    text_parts = []
    think_parts = []
    for p in (cand.get("content") or {}).get("parts", []):
        if p.get("thought"):
            think_parts.append(p.get("text", ""))
        elif "text" in p:
            text_parts.append(p["text"])

    cleaned, thinking = extract_think_tags("\n".join(text_parts), "\n".join(think_parts) or None)
    usage = data.get("usageMetadata") or {}
    in_tok = int(usage.get("promptTokenCount") or 0)
    out_tok = int(usage.get("candidatesTokenCount") or 0)
    think_tok = int(usage.get("thoughtsTokenCount") or 0)
    return LLMCallResult(
        response_text=cleaned,
        thinking_trace=thinking,
        latency_ms=int(elapsed_s * 1000),
        tokens_per_sec=round(out_tok / elapsed_s, 1),
        input_tokens=in_tok,
        output_tokens=out_tok,
        thinking_tokens=think_tok,
        # Gemini bills thoughtsTokenCount at the output token rate.
        cost_usd=estimate_cost_usd("gemini", model_id, in_tok, out_tok + think_tok),
    )
