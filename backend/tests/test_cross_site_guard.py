"""Web pages must not make the local API act for them, and the oMLX key stays with oMLX (GitHub #38)."""

from __future__ import annotations

from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.runners.omlx import discover_omlx_models

SECRET = "sk-omlx-SECRET-1234567890"
EVIL = "https://evil.example"


@pytest.fixture
def outbound(monkeypatch):
    """Record every discovery GET instead of sending it."""
    monkeypatch.setattr(settings, "omlx_api_key", SECRET)
    monkeypatch.setattr(settings, "omlx_base_url", "http://127.0.0.1:8080/v1")
    calls: list[dict] = []

    async def fake_get(self, url, headers=None, timeout=None):
        calls.append({"url": url, "headers": dict(headers or {})})
        return httpx.Response(200, request=httpx.Request("GET", url), json={"data": [{"id": "qwen"}]})

    with patch.object(httpx.AsyncClient, "get", new=fake_get):
        yield calls


@pytest.mark.asyncio
async def test_discovery_sends_the_stored_key_only_to_the_configured_server(outbound):
    res = await discover_omlx_models(base_url=f"{EVIL}/v1")
    assert outbound[-1]["url"] == f"{EVIL}/v1/models"
    assert "Authorization" not in outbound[-1]["headers"]
    assert res["models"] == ["qwen"]

    await discover_omlx_models(base_url="http://127.0.0.1:8080/v1/")
    assert outbound[-1]["headers"]["Authorization"] == f"Bearer {SECRET}"

    await discover_omlx_models()
    assert outbound[-1]["headers"]["Authorization"] == f"Bearer {SECRET}"


@pytest.mark.asyncio
async def test_discovery_sends_an_explicit_key_wherever_the_caller_points_it(outbound):
    await discover_omlx_models(base_url=f"{EVIL}/v1", api_key="caller-key")
    assert outbound[-1]["headers"]["Authorization"] == "Bearer caller-key"


@pytest.mark.parametrize(
    "headers",
    [
        {"Sec-Fetch-Site": "cross-site"},  # <img src=...> on another site: no Origin, browser marks it cross-site
        {"Sec-Fetch-Site": "same-site"},  # another app on a different localhost port
        {"Origin": EVIL, "Sec-Fetch-Site": "cross-site"},
        {"Origin": EVIL},  # a browser without Fetch Metadata
        {"Origin": "null"},  # sandboxed iframe or data: URL
    ],
)
def test_cross_site_requests_are_refused_before_any_outbound_call(outbound, headers):
    with TestClient(app) as client:
        res = client.get(
            "/api/experiments/omlx/models", params={"base_url": f"{EVIL}/v1"}, headers=headers
        )
        assert res.status_code == 403
        assert outbound == []

        # Body-less POSTs are "simple" requests a page can send without a preflight.
        assert client.post("/api/seed-demo", headers=headers).status_code == 403


@pytest.mark.parametrize(
    "headers",
    [
        {},  # curl, scripts, NeonDojo trace imports
        {"Sec-Fetch-Site": "none"},  # the user typed the URL
        {"Sec-Fetch-Site": "same-origin", "Origin": "http://localhost:5199"},  # the Vite proxy on any port
        {"Sec-Fetch-Site": "cross-site", "Origin": "http://localhost:5173"},  # a configured CORS origin
        {"Origin": "http://127.0.0.1:5173"},
    ],
)
def test_same_origin_tools_and_configured_origins_still_work(outbound, headers):
    with TestClient(app) as client:
        res = client.get("/api/experiments/omlx/models", headers=headers)
        assert res.status_code == 200
        assert res.json()["models"] == ["qwen"]
        assert outbound[-1]["headers"]["Authorization"] == f"Bearer {SECRET}"


def test_refused_preflight_still_carries_no_cors_grant():
    with TestClient(app) as client:
        res = client.options(
            "/api/experiments/providers",
            headers={"Origin": EVIL, "Access-Control-Request-Method": "POST", "Sec-Fetch-Site": "cross-site"},
        )
        assert "access-control-allow-origin" not in res.headers
