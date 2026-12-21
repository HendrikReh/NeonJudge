"""Single provider dispatch shared by the experiment orchestrator and the LLM judge."""

from __future__ import annotations

from typing import Awaitable, Callable, Dict, Optional, Tuple

from ..config import settings
from .base import LLMCallResult
from .hyperscalers import call_anthropic, call_gemini
from .omlx import call_openai_compatible

# Settings are read at call time: POST /api/experiments/providers changes them while the app runs.
_OPENAI_COMPATIBLE: Dict[str, Callable[[], Tuple[str, str]]] = {
    "omlx": lambda: (settings.omlx_base_url, settings.omlx_api_key),
    "openai": lambda: (settings.openai_base_url, settings.openai_api_key),
    "openrouter": lambda: (settings.openrouter_base_url, settings.openrouter_api_key),
}
_NATIVE: Dict[str, Tuple[Callable[..., Awaitable[LLMCallResult]], Callable[[], str]]] = {
    "anthropic": (call_anthropic, lambda: settings.anthropic_api_key),
    "gemini": (call_gemini, lambda: settings.gemini_api_key),
}

SUPPORTED_PROVIDERS = tuple(_OPENAI_COMPATIBLE) + tuple(_NATIVE)


async def call_provider(
    provider: str,
    model_id: str,
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float,
    max_tokens: int,
    image_path: Optional[str] = None,
    enable_thinking: Optional[bool] = None,
    effort: Optional[str] = None,
) -> LLMCallResult:
    """
    Call a real LLM provider by name (case-insensitive). `mock` is not handled here:
    the orchestrator and the judge each have their own deterministic mock.
    `enable_thinking` only affects oMLX (sent as chat_template_kwargs); `effort` applies to Anthropic and OpenAI reasoning models.
    """
    prov = provider.lower()
    if prov in _OPENAI_COMPATIBLE:
        base_url, api_key = _OPENAI_COMPATIBLE[prov]()
        return await call_openai_compatible(
            base_url=base_url,
            api_key=api_key,
            provider=prov,
            model_id=model_id,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            image_path=image_path,
            temperature=temperature,
            max_tokens=max_tokens,
            enable_thinking=enable_thinking,
            effort=effort if prov == "openai" else None,
        )
    if prov in _NATIVE:
        call, api_key = _NATIVE[prov]
        extra = {"effort": effort} if prov == "anthropic" and effort else {}
        return await call(
            api_key=api_key(),
            model_id=model_id,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            image_path=image_path,
            temperature=temperature,
            max_tokens=max_tokens,
            **extra,
        )
    return LLMCallResult(response_text="", error_message=f"Unsupported provider: {provider}")
