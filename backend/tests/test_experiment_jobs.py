"""Experiment matrices run as background jobs: progress, cancel, resume, retry, concurrency (NeonJudge-xn1.15)."""

import asyncio
import weakref

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.db.database import Base, get_db
from app.db.models import ExperimentRun, LLMResponse
from app.db.schemas import ExperimentLaunchRequest, ModelSpec
from app.main import app
from app.runners import orchestrator
from app.runners.base import LLMCallResult


@pytest.fixture()
def env(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'jobs.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=eng)

    def override_get_db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    benchmark_id = client.post("/api/seed-demo").json()["benchmark_id"]
    yield client, factory, benchmark_id
    app.dependency_overrides.clear()


@pytest.fixture()
def fast_retries(monkeypatch):
    monkeypatch.setattr(settings.runner, "backoff_s", 0.0)
    monkeypatch.setattr(orchestrator, "_semaphores", weakref.WeakKeyDictionary())


def _one_run(factory, benchmark_id, provider="omlx", model_id="m"):
    req = ExperimentLaunchRequest(benchmark_id=benchmark_id, models=[ModelSpec(provider=provider, model_id=model_id)])
    with factory() as db:
        return orchestrator.create_runs(db, req)[0].id


def _run_state(factory, run_id):
    with factory() as db:
        run = db.get(ExperimentRun, run_id)
        items = [r.benchmark_item_id for r in run.responses]
        return run.status, items, [r.error_message for r in run.responses]


def test_launch_queues_runs_and_reports_progress(env):
    client, _factory, benchmark_id = env
    res = client.post(
        "/api/experiments/run",
        json={"benchmark_id": benchmark_id, "models": [{"provider": "mock", "model_id": "demo-elite-claude"}]},
    )
    assert res.status_code == 200
    launched = res.json()["runs"][0]
    # The launch response is written before the background job starts.
    assert launched["status"] == "queued" and launched["response_count"] == 0
    assert launched["total_items"] == 3

    # TestClient finishes background tasks before returning, so the run is now done.
    run = next(r for r in client.get(f"/api/experiments/runs?benchmark_id={benchmark_id}").json() if r["id"] == launched["id"])
    assert run["status"] == "completed"
    assert run["response_count"] == run["total_items"] == 3


def test_cancel_stops_new_calls_and_resume_fills_only_missing_items(env, fast_retries, monkeypatch):
    client, factory, benchmark_id = env
    run_id = _one_run(factory, benchmark_id)
    calls = []

    async def fake_provider(model, **kwargs):
        calls.append(kwargs["target_move"])
        if len(calls) == 1:
            # The reviewer presses Cancel while the first call is in flight.
            assert client.post(f"/api/experiments/runs/{run_id}/cancel").status_code == 200
        return LLMCallResult(response_text=f"{kwargs['target_move']} is best.")

    monkeypatch.setattr(orchestrator, "_invoke_provider", fake_provider)
    monkeypatch.setattr(settings.runner, "concurrency", {"omlx": 1})

    assert asyncio.run(orchestrator.process_run(factory, run_id)) == "cancelled"
    status, items, _ = _run_state(factory, run_id)
    assert status == "cancelled" and len(items) == 1 and len(calls) == 1

    # Completed runs cannot be resumed; cancelled ones can, and only missing items are generated.
    res = client.post(f"/api/experiments/runs/{run_id}/resume")
    assert res.status_code == 200 and res.json()["status"] == "queued"
    status, items, _ = _run_state(factory, run_id)
    assert status == "completed"
    assert len(items) == len(set(items)) == 3
    assert len(calls) == 3
    assert client.post(f"/api/experiments/runs/{run_id}/resume").status_code == 409
    assert client.post(f"/api/experiments/runs/{run_id}/cancel").status_code == 409


def test_transient_errors_are_retried_and_permanent_ones_are_not(env, fast_retries, monkeypatch):
    _client, factory, benchmark_id = env
    attempts: dict[str, int] = {}

    async def flaky(model, **kwargs):
        key = f"{model.model_id}:{kwargs['target_move']}"
        attempts[key] = attempts.get(key, 0) + 1
        if model.model_id == "flaky" and attempts[key] == 1:
            return LLMCallResult(response_text="", error_message="HTTP 429 Too Many Requests")
        if model.model_id == "badkey":
            return LLMCallResult(response_text="", error_message="HTTP 401: invalid x-api-key")
        return LLMCallResult(response_text=f"{kwargs['target_move']} is best.")

    monkeypatch.setattr(orchestrator, "_invoke_provider", flaky)

    flaky_run = _one_run(factory, benchmark_id, model_id="flaky")
    assert asyncio.run(orchestrator.process_run(factory, flaky_run)) == "completed"
    assert _run_state(factory, flaky_run)[2] == [None, None, None]

    bad_run = _one_run(factory, benchmark_id, model_id="badkey")
    assert asyncio.run(orchestrator.process_run(factory, bad_run)) == "completed_with_errors"
    assert all(n == 1 for k, n in attempts.items() if k.startswith("badkey:"))
    assert all(n == 2 for k, n in attempts.items() if k.startswith("flaky:"))


def test_calls_respect_the_per_provider_concurrency_limit(env, fast_retries, monkeypatch):
    _client, factory, benchmark_id = env
    in_flight = {"now": 0, "max": 0}

    async def slow(model, **kwargs):
        in_flight["now"] += 1
        in_flight["max"] = max(in_flight["max"], in_flight["now"])
        await asyncio.sleep(0.02)
        in_flight["now"] -= 1
        return LLMCallResult(response_text="ok")

    monkeypatch.setattr(orchestrator, "_invoke_provider", slow)
    monkeypatch.setattr(settings.runner, "concurrency", {"omlx": 2})
    run_ids = [_one_run(factory, benchmark_id, model_id=f"m{i}") for i in range(3)]

    asyncio.run(orchestrator.process_runs(factory, run_ids))
    assert in_flight["max"] == 2
    assert all(_run_state(factory, rid)[0] == "completed" for rid in run_ids)


def test_runs_left_running_by_a_stopped_server_become_resumable(env):
    client, factory, benchmark_id = env
    run_id = _one_run(factory, benchmark_id, provider="mock", model_id="demo-elite-claude")
    with factory() as db:
        db.get(ExperimentRun, run_id).status = "running"
        db.commit()
        assert orchestrator.mark_interrupted_runs(db) == 1
        assert db.get(ExperimentRun, run_id).status == "interrupted"

    assert client.post(f"/api/experiments/runs/{run_id}/resume").status_code == 200
    with factory() as db:
        assert db.query(LLMResponse).filter(LLMResponse.run_id == run_id).count() == 3
    assert client.post("/api/experiments/runs/99999/cancel").status_code == 404
