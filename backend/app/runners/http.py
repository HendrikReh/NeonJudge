"""Shared async HTTP plumbing for provider runners: one pooled client per event loop."""

from __future__ import annotations

import asyncio
import time
import weakref
from typing import Optional

import httpx

from ..config import settings
from .base import LLMCallResult, redact_secrets

_clients: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient]" = weakref.WeakKeyDictionary()


def get_client() -> httpx.AsyncClient:
    """Pooled client for the running loop (an AsyncClient's connections belong to one loop)."""
    loop = asyncio.get_running_loop()
    client = _clients.get(loop)
    if client is None or client.is_closed:
        client = httpx.AsyncClient(timeout=settings.http.timeout_s)
        _clients[loop] = client
    return client


async def close_client() -> None:
    """Close the running loop's client (app shutdown)."""
    client = _clients.pop(asyncio.get_running_loop(), None)
    if client is not None:
        await client.aclose()


def _error_detail(exc: httpx.HTTPStatusError) -> str:
    try:
        err_json = exc.response.json()
    except Exception:
        return (exc.response.text or "").strip()[: settings.http.error_detail_chars]
    if isinstance(err_json, dict):
        err_obj = err_json.get("error")
        if isinstance(err_obj, dict) and err_obj.get("message"):
            return str(err_obj["message"])
        if err_json.get("detail"):
            return str(err_json["detail"])
    return ""


def describe_error(exc: Exception) -> str:
    """
    Never-empty message for a failed call. httpx timeouts and dropped connections often stringify to '',
    which callers would read as success; the wording here also marks them as transient for `call_with_retry`.
    """
    name = type(exc).__name__
    detail = f"{name}: {exc}" if str(exc) else name
    if isinstance(exc, httpx.TimeoutException):
        return f"Request timed out ({detail})"
    if isinstance(exc, (httpx.NetworkError, httpx.RemoteProtocolError)):
        return f"Connection error ({detail})"
    return str(exc) or name


async def post_json(
    url: str, headers: dict, body: dict, secret: Optional[str]
) -> tuple[Optional[dict], float, Optional[LLMCallResult]]:
    """
    POST a JSON body. Returns (data, elapsed_s, None) on success, or (None, elapsed_s, error_result)
    with any secret redacted from the error message.
    """
    t0 = time.perf_counter()
    try:
        resp = await get_client().post(url, headers=headers, json=body)
        resp.raise_for_status()
        data = resp.json()
    except httpx.HTTPStatusError as exc:
        detail = _error_detail(exc)
        msg = f"HTTP {exc.response.status_code}: {detail}" if detail else str(exc)
        return None, 0.0, _error_result(msg, t0, secret)
    except Exception as exc:
        return None, 0.0, _error_result(describe_error(exc), t0, secret)
    return data, max(0.001, time.perf_counter() - t0), None


def _error_result(message: str, t0: float, secret: Optional[str]) -> LLMCallResult:
    return LLMCallResult(
        response_text="",
        latency_ms=int((time.perf_counter() - t0) * 1000),
        error_message=redact_secrets(message, secret),
    )
