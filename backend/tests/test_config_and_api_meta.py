"""neonjudge.toml loading, CORS lock-down, GET /api/meta and SQL-aggregated run stats."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings, settings
from app.db.database import SessionLocal
from app.db.models import LLMResponse, ReviewSession
from app.main import app
from app.runners.base import estimate_cost_usd


def test_toml_supplies_tunables_and_env_overrides_them(monkeypatch):
    assert settings.pricing.models["claude-opus-4-8"] == (5.0, 25.0)
    assert settings.runner.concurrency["omlx"] == 1
    monkeypatch.setenv("RUNNER__MAX_ATTEMPTS", "7")
    monkeypatch.setenv("JUDGE__EXCERPT_CHARS", "120")
    fresh = Settings()
    assert fresh.runner.max_attempts == 7 and fresh.judge.excerpt_chars == 120
    assert fresh.runner.concurrency["omlx"] == 1  # untouched keys still come from the TOML


def test_unknown_models_use_the_configured_fallback_rate(monkeypatch):
    monkeypatch.setattr(settings.pricing, "fallback", (1.0, 3.0))
    assert estimate_cost_usd("openai", "some-new-model", 10**6, 10**6) == 4.0
    assert estimate_cost_usd("omlx", "anything", 10**6, 10**6) == 0.0


def test_cors_rejects_unconfigured_origins():
    with TestClient(app) as client:
        evil = client.options(
            "/api/experiments/providers",
            headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
        )
        assert "access-control-allow-origin" not in evil.headers
        ok_origin = settings.cors_origins[0]
        ok = client.options(
            "/api/experiments/providers",
            headers={"Origin": ok_origin, "Access-Control-Request-Method": "POST"},
        )
        assert ok.headers["access-control-allow-origin"] == ok_origin
        assert "access-control-allow-credentials" not in ok.headers


def test_meta_serves_frontend_options_from_config():
    with TestClient(app) as client:
        meta = client.get("/api/meta").json()
    assert {r["id"] for r in meta["board_reps"]} >= {"structured_points", "vision_png"}
    assert set(meta["choose_move_blocked"]) == {"engine_grounded", "before_after_diff"}
    assert meta["defaults"]["model"]["max_tokens"] == settings.defaults.model.max_tokens
    assert meta["ui"]["run_poll_interval_ms"] == settings.ui.run_poll_interval_ms


def test_run_list_stats_match_the_stored_responses():
    with TestClient(app) as client:
        client.post("/api/seed-demo")
        # Open blind sessions hide per-run error and pass counts (GitHub #42): close them to compare sums.
        with SessionLocal() as db:
            db.query(ReviewSession).filter(ReviewSession.status != "finalized").update({"status": "finalized"})
            db.commit()
        runs = client.get("/api/experiments/runs").json()
    assert runs
    with SessionLocal() as db:
        for run in runs:
            rows = db.query(LLMResponse).filter(LLMResponse.run_id == run["id"]).all()
            assert run["response_count"] == len(rows)
            assert run["code_eval_pass_count"] == sum(1 for r in rows if r.code_eval_passed)
            assert run["error_count"] == sum(1 for r in rows if r.error_message)
            assert run["total_cost_usd"] == round(sum(r.cost_usd for r in rows), 4)
