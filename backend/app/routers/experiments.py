"""Experiment matrix runner, provider settings, oMLX discovery, and rendered PNG serving."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..config import settings
from ..db.database import get_db
from ..db.models import ExperimentRun
from ..db.schemas import ExperimentLaunchRequest, ProviderSettingsUpdate
from ..runners.omlx import discover_omlx_models
from ..runners.orchestrator import execute_experiment_matrix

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


@router.post("/run")
async def run_experiments(req: ExperimentLaunchRequest, db: Session = Depends(get_db)):
    if not req.models:
        raise HTTPException(status_code=400, detail="Select at least one model")
    runs = await execute_experiment_matrix(db, req)
    return {
        "runs_created": len(runs),
        "runs": [
            {
                "id": r.id,
                "model_provider": r.model_provider,
                "model_id": r.model_id,
                "prompt_mode": r.prompt_mode,
                "board_rep": r.board_rep,
                "status": r.status,
                "response_count": len(r.responses),
                "code_eval_pass_count": sum(1 for resp in r.responses if resp.code_eval_passed),
            }
            for r in runs
        ],
    }


@router.get("/runs")
def list_runs(benchmark_id: Optional[int] = Query(default=None), db: Session = Depends(get_db)):
    q = db.query(ExperimentRun).order_by(ExperimentRun.created_at.desc())
    if benchmark_id is not None:
        q = q.filter(ExperimentRun.benchmark_id == benchmark_id)
    rows = q.all()
    return [
        {
            "id": r.id,
            "benchmark_id": r.benchmark_id,
            "model_provider": r.model_provider,
            "model_id": r.model_id,
            "prompt_mode": r.prompt_mode,
            "board_rep": r.board_rep,
            "framing_mode": r.framing_mode,
            "status": r.status,
            "created_at": r.created_at.isoformat(),
            "response_count": len(r.responses),
            "code_eval_pass_count": sum(1 for resp in r.responses if resp.code_eval_passed),
            "error_count": sum(1 for resp in r.responses if resp.error_message),
            "first_error": next((resp.error_message for resp in r.responses if resp.error_message), None),
            "avg_tps": round(
                sum(resp.tokens_per_sec for resp in r.responses) / max(1, len(r.responses)), 1
            ),
            "total_cost_usd": round(sum(resp.cost_usd for resp in r.responses), 4),
        }
        for r in rows
    ]


@router.get("/renders/{filename}")
def get_rendered_board_image(filename: str):
    safe_name = Path(filename).name
    path = settings.renders_dir / safe_name
    if not path.exists():
        raise HTTPException(status_code=404, detail="Rendered board image not found")
    return FileResponse(path, media_type="image/png")
