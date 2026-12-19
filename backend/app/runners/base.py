"""Base runner protocol, thinking-trace extractor, and pricing table."""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple

# Approximate USD per 1M tokens (input, output) for cost telemetry estimation
MODEL_PRICING_PER_1M: dict[str, Tuple[float, float]] = {
    "gpt-4o": (2.50, 10.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1": (2.00, 8.00),
    "o3": (2.00, 8.00),
    "o4-mini": (1.10, 4.40),
    "claude-fable-5-2": (8.00, 40.00),
    "claude-fable-5": (10.00, 50.00),
    "claude-mythos-5-2": (8.00, 40.00),
    "claude-mythos-5": (10.00, 50.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-opus-5": (5.00, 25.00),
    "claude-opus-4-8": (5.00, 25.00),
    "claude-opus-4-7": (5.00, 25.00),
    "claude-opus-4-6": (5.00, 25.00),
    "claude-opus-4-5": (5.00, 25.00),
    "claude-opus-4": (15.00, 75.00),
    "claude-sonnet-5": (2.00, 10.00),
    "claude-sonnet-4": (3.00, 15.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-haiku-4-5": (1.00, 5.00),
    "claude-3-7-sonnet": (3.00, 15.00),
    "gemini-2.5-pro": (1.25, 10.00),
    "gemini-2.5-flash": (0.15, 0.60),
}


@dataclass
class LLMCallResult:
    response_text: str
    thinking_trace: Optional[str] = None
    latency_ms: int = 0
    tokens_per_sec: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    thinking_tokens: int = 0
    cost_usd: float = 0.0
    error_message: Optional[str] = None


def estimate_cost_usd(provider: str, model_id: str, input_tokens: int, output_tokens: int) -> float:
    if provider in ("omlx", "mock"):
        return 0.0
    mid = model_id.lower()
    # Longest key first, so "claude-opus-4-8" wins over the older "claude-opus-4" rate.
    for prefix in sorted(MODEL_PRICING_PER_1M, key=len, reverse=True):
        in_rate, out_rate = MODEL_PRICING_PER_1M[prefix]
        if prefix in mid:
            return round((input_tokens / 1_000_000) * in_rate + (output_tokens / 1_000_000) * out_rate, 5)
    # Conservative fallback estimate
    return round((input_tokens / 1_000_000) * 2.0 + (output_tokens / 1_000_000) * 8.0, 5)


_QUERY_KEY_RE = re.compile(r"(?i)([?&](?:key|api_key|apikey|access_token)=)[^&\s'\"]+")
_MIN_SECRET_LEN = 8  # shorter values (e.g. test stubs) would redact ordinary text


def redact_secrets(text: Optional[str], *secrets: Optional[str]) -> Optional[str]:
    """Mask API keys in text that will be persisted or shown (error messages, details)."""
    if not text:
        return text
    out = _QUERY_KEY_RE.sub(r"\1***", text)
    for secret in secrets:
        if secret and len(secret) >= _MIN_SECRET_LEN:
            out = out.replace(secret, "***")
    return out


def extract_think_tags(text: str, existing_thinking: Optional[str] = None) -> Tuple[str, Optional[str]]:
    """Separate `<think>...</think>` reasoning blocks from final user-facing explanation."""
    matches = re.findall(r"<think>(.*?)</think>", text, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE).strip()
    parts = [p for p in [existing_thinking, *matches] if p and p.strip()]
    thinking = "\n\n".join(p.strip() for p in parts) if parts else None
    return cleaned, thinking


def encode_image_base64(image_path: Optional[str]) -> Optional[str]:
    if not image_path:
        return None
    p = Path(image_path)
    if not p.exists():
        return None
    return base64.b64encode(p.read_bytes()).decode("ascii")
