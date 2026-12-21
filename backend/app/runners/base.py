"""Base runner result type, cost estimate, thinking-trace extractor and image encoding."""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional, Tuple

from ..config import settings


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


def _price_key(model_id: str) -> str:
    """Model ids as the price table compares them: no `vendor/` part, and `4.8` written like `4-8`."""
    return model_id.lower().rsplit("/", 1)[-1].replace(".", "-")


def model_rates(model_id: str) -> Tuple[float, float]:
    """USD per 1M (input, output) tokens: the longest `[pricing.models]` key that prefixes the id, else the fallback."""
    mid = _price_key(model_id)
    matches = [
        (len(key), rates)
        for key, rates in ((_price_key(k), v) for k, v in settings.pricing.models.items())
        # The key must end at a separator: "gpt-4.1" is not a prefix of "gpt-4-1106-preview".
        if mid.startswith(key) and not mid[len(key) : len(key) + 1].isalnum()
    ]
    return max(matches)[1] if matches else settings.pricing.fallback


def estimate_cost_usd(provider: str, model_id: str, input_tokens: int, output_tokens: int) -> float:
    """Approximate cost from the `[pricing]` table in neonjudge.toml; local and mock providers are free."""
    if provider in ("omlx", "mock"):
        return 0.0
    in_rate, out_rate = model_rates(model_id)
    return round((input_tokens / 1_000_000) * in_rate + (output_tokens / 1_000_000) * out_rate, 5)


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
    return _encode_file(str(p), p.stat().st_mtime_ns)


@lru_cache(maxsize=64)
def _encode_file(path: str, _mtime_ns: int) -> str:
    # Rendered PNGs are content-addressed, so repeated samples of one position reuse the encoding.
    return base64.b64encode(Path(path).read_bytes()).decode("ascii")
