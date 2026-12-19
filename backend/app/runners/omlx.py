"""Local Apple Silicon oMLX provider (OpenAI-compatible server + model discovery)."""

from __future__ import annotations

import time
from typing import List, Optional

import httpx

from ..config import settings
from .base import LLMCallResult, encode_image_base64, extract_think_tags, redact_secrets


async def discover_omlx_models(base_url: Optional[str] = None, api_key: Optional[str] = None) -> dict:
    """Query local oMLX `/v1/models` endpoint to auto-discover loaded Apple Silicon models."""
    url = (base_url or settings.omlx_base_url).rstrip("/")
    key = api_key or settings.omlx_api_key
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            resp = await client.get(f"{url}/models", headers={"Authorization": f"Bearer {key}"})
            resp.raise_for_status()
            payload = resp.json()
            models: List[str] = [m["id"] for m in payload.get("data", []) if "id" in m]
            return {"reachable": True, "base_url": url, "models": models, "error": None}
    except Exception as exc:
        return {"reachable": False, "base_url": url, "models": [], "error": redact_secrets(str(exc), key)}


async def call_openai_compatible(
    base_url: str,
    api_key: str,
    provider: str,
    model_id: str,
    system_prompt: str,
    user_prompt: str,
    image_path: Optional[str] = None,
    temperature: float = 0.2,
    max_tokens: int = 4096,
    enable_thinking: Optional[bool] = None,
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

    body: dict = {
        "model": model_id,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if provider == "omlx" and enable_thinking is not None:
        body["chat_template_kwargs"] = {"enable_thinking": enable_thinking}

    t0 = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(url, headers=headers, json=body)
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPStatusError as exc:
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        detail = ""
        try:
            err_json = exc.response.json()
            if isinstance(err_json, dict):
                err_obj = err_json.get("error")
                if isinstance(err_obj, dict) and err_obj.get("message"):
                    detail = str(err_obj["message"])
                elif err_json.get("detail"):
                    detail = str(err_json["detail"])
        except Exception:
            detail = (exc.response.text or "").strip()[:300]
        msg_str = f"HTTP {exc.response.status_code}: {detail}" if detail else str(exc)
        return LLMCallResult(response_text="", latency_ms=elapsed_ms, error_message=redact_secrets(msg_str, api_key))
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        return LLMCallResult(response_text="", latency_ms=elapsed_ms, error_message=redact_secrets(str(exc), api_key))

    elapsed_s = max(0.001, time.perf_counter() - t0)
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

    from .base import estimate_cost_usd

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
