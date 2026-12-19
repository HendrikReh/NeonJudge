"""Experiment matrix runner, provider settings, oMLX discovery, and rendered PNG serving."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session, sessionmaker

from ..config import settings
from ..db.database import get_db
from ..db.models import BenchmarkItem, ExperimentRun
from ..db.schemas import ExperimentLaunchRequest, ProviderSettingsUpdate
from ..runners.omlx import discover_omlx_models
from ..runners.orchestrator import (
    cancel_run,
    create_runs,
    is_processing,
    process_runs,
    requeue_run,
    run_samples,
)

router = APIRouter(prefix="/api/experiments", tags=["experiments"])


@router.get("/providers")
def get_provider_settings():
    return {
        "omlx_base_url": settings.omlx_base_url,
        "has_omlx_key": bool(settings.omlx_api_key),
        "openai_base_url": settings.openai_base_url,
        "has_openai_key": bool(settings.openai_api_key),
        "has_anthropic_key": bool(settings.anthropic_api_key),
        "has_gemini_key": bool(settings.gemini_api_key),
        "has_openrouter_key": bool(settings.openrouter_api_key),
    }


@router.post("/providers")
def update_provider_settings(req: ProviderSettingsUpdate):
    if req.omlx_base_url is not None:
        settings.omlx_base_url = req.omlx_base_url
    if req.omlx_api_key is not None:
        settings.omlx_api_key = req.omlx_api_key
    if req.openai_api_key is not None:
        settings.openai_api_key = req.openai_api_key
    if req.openai_base_url is not None:
        settings.openai_base_url = req.openai_base_url
    if req.anthropic_api_key is not None:
        settings.anthropic_api_key = req.anthropic_api_key
    if req.gemini_api_key is not None:
        settings.gemini_api_key = req.gemini_api_key
    if req.openrouter_api_key is not None:
        settings.openrouter_api_key = req.openrouter_api_key
    return get_provider_settings()


@router.get("/omlx/models")
async def get_omlx_models(base_url: Optional[str] = Query(default=None)):
    return await discover_omlx_models(base_url=base_url)


def _session_factory(db: Session) -> sessionmaker:
    """Background jobs open their own sessions on the same database as the request."""
    return sessionmaker(bind=db.get_bind(), autocommit=False, autoflush=False)


def _serialize_run(r: ExperimentRun, total_items: int) -> dict:
    return {
        "id": r.id,
        "benchmark_id": r.benchmark_id,
        "model_provider": r.model_provider,
        "model_id": r.model_id,
        "effort": r.effort,
        "model_label": r.model_label,
        "prompt_label": r.prompt_label,
        "prompt_mode": r.prompt_mode,
        "board_rep": r.board_rep,
        "framing_mode": r.framing_mode,
        "status": r.status,
        "created_at": r.created_at.isoformat(),
        "total_items": total_items,
        "n_samples": run_samples(r),
        "expected_responses": total_items * run_samples(r),
        "response_count": len(r.responses),
        "code_eval_pass_count": sum(1 for resp in r.responses if resp.code_eval_passed),
        "error_count": sum(1 for resp in r.responses if resp.error_message),
        "first_error": next((resp.error_message for resp in r.responses if resp.error_message), None),
        "avg_tps": round(sum(resp.tokens_per_sec for resp in r.responses) / max(1, len(r.responses)), 1),
        "total_cost_usd": round(sum(resp.cost_usd for resp in r.responses), 4),
    }


def _item_counts(db: Session, benchmark_ids: set[int]) -> dict[int, int]:
    return {
        bid: db.query(BenchmarkItem).filter(BenchmarkItem.benchmark_id == bid).count() for bid in benchmark_ids
    }


@router.post("/run")
def run_experiments(req: ExperimentLaunchRequest, background: BackgroundTasks, db: Session = Depends(get_db)):
    """Queue the matrix and return at once; progress is polled from GET /runs."""
    if not req.models:
        raise HTTPException(status_code=400, detail="Select at least one model")
    try:
        runs = create_runs(db, req)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    background.add_task(process_runs, _session_factory(db), [r.id for r in runs])
    total = _item_counts(db, {req.benchmark_id})[req.benchmark_id]
    return {"runs_created": len(runs), "runs": [_serialize_run(r, total) for r in runs]}


@router.get("/runs")
def list_runs(benchmark_id: Optional[int] = Query(default=None), db: Session = Depends(get_db)):
    q = db.query(ExperimentRun).order_by(ExperimentRun.created_at.desc())
    if benchmark_id is not None:
        q = q.filter(ExperimentRun.benchmark_id == benchmark_id)
    rows = q.all()
    totals = _item_counts(db, {r.benchmark_id for r in rows})
    return [_serialize_run(r, totals[r.benchmark_id]) for r in rows]


def _get_run(db: Session, run_id: int) -> ExperimentRun:
    run = db.get(ExperimentRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Experiment run not found")
    return run


@router.post("/runs/{run_id}/cancel")
def cancel_experiment_run(run_id: int, db: Session = Depends(get_db)):
    """Stop scheduling calls; responses already in flight are still stored."""
    run = _get_run(db, run_id)
    if run.status not in ("queued", "running"):
        raise HTTPException(status_code=409, detail=f"Run is {run.status}, not queued or running")
    cancel_run(db, run)
    return _serialize_run(run, _item_counts(db, {run.benchmark_id})[run.benchmark_id])


@router.post("/runs/{run_id}/resume")
def resume_experiment_run(run_id: int, background: BackgroundTasks, db: Session = Depends(get_db)):
    """Re-queue a cancelled, interrupted or failed run; items that already have a response are skipped."""
    run = _get_run(db, run_id)
    if is_processing(run.id):
        raise HTTPException(status_code=409, detail="Run is still finishing its in-flight calls; try again shortly")
    if not requeue_run(db, run):
        raise HTTPException(status_code=409, detail=f"Run is {run.status}; only cancelled, interrupted or failed runs resume")
    background.add_task(process_runs, _session_factory(db), [run.id])
    return _serialize_run(run, _item_counts(db, {run.benchmark_id})[run.benchmark_id])


@router.get("/renders/{filename}")
def get_rendered_board_image(filename: str):
    safe_name = Path(filename).name
    path = settings.renders_dir / safe_name
    if not path.exists():
        raise HTTPException(status_code=404, detail="Rendered board image not found")
    return FileResponse(path, media_type="image/png")
