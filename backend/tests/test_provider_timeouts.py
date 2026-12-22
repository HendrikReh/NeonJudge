"""Timeouts and dropped connections are provider errors, never successful empty answers (NeonJudge-azw.2)."""

import weakref

import httpx
import pytest

from app.config import settings
from app.runners import omlx, orchestrator
from app.runners.http import describe_error
from app.runners.omlx import call_openai_compatible, discover_omlx_models


@pytest.fixture()
def fast_retries(monkeypatch):
    monkeypatch.setattr(settings.runner, "backoff_s", 0.0)
    monkeypatch.setattr(orchestrator, "_semaphores", weakref.WeakKeyDictionary())


def _call():
    return call_openai_compatible(
        base_url="http://127.0.0.1:9/v1", api_key="", provider="omlx", model_id="m", system_prompt="sys", user_prompt="usr"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exc",
    [
        httpx.ReadTimeout(""),  # what httpx raises when a slow model exceeds [http].timeout_s
        httpx.ConnectTimeout(""),
        httpx.ReadError(""),
        httpx.RemoteProtocolError("Server disconnected without sending a response."),
    ],
    ids=lambda e: type(e).__name__,
)
async def test_transport_failures_are_reported_and_retried(exc, fast_retries, monkeypatch):
    attempts = []

    async def failing_post(self, url, headers=None, json=None):
        attempts.append(url)
        raise exc

    monkeypatch.setattr(httpx.AsyncClient, "post", failing_post)
    res = await orchestrator.call_with_retry("fake", _call)

    assert type(exc).__name__ in res.error_message
    assert len(attempts) == settings.runner.max_attempts


@pytest.mark.asyncio
async def test_a_timeout_that_recovers_returns_the_answer(fast_retries, monkeypatch):
    attempts = []

    async def slow_once(self, url, headers=None, json=None):
        attempts.append(url)
        if len(attempts) == 1:
            raise httpx.ReadTimeout("")
        body = {"choices": [{"message": {"content": "8/5 6/5 is best."}}], "usage": {}}
        return httpx.Response(200, request=httpx.Request("POST", url), json=body)

    monkeypatch.setattr(httpx.AsyncClient, "post", slow_once)
    res = await orchestrator.call_with_retry("fake", _call)

    assert res.error_message is None
    assert res.response_text == "8/5 6/5 is best."
    assert len(attempts) == 2


def test_other_errors_are_never_blank_and_stay_permanent():
    assert describe_error(ValueError()) == "ValueError"
    assert describe_error(ValueError("bad JSON")) == "bad JSON"
    bad_url = describe_error(httpx.UnsupportedProtocol("Request URL is missing a protocol."))
    assert bad_url and not orchestrator._TRANSIENT_RE.search(bad_url)


@pytest.mark.asyncio
async def test_model_discovery_reports_a_timeout(monkeypatch):
    class SlowClient:
        async def get(self, *args, **kwargs):
            raise httpx.ReadTimeout("")

    monkeypatch.setattr(omlx, "get_client", SlowClient)
    res = await discover_omlx_models()
    assert res["reachable"] is False and "timed out" in res["error"]
