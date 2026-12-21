"""Experiment matrix runner, provider settings, oMLX discovery, and rendered PNG serving."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import case, func
from sqlalchemy.orm import Session, sessionmaker

from ..blinding import blind_run_aggregates, runs_under_blind_review
from ..config import settings
from ..db.database import get_db
from ..db.models import Benchmark, BenchmarkItem, ExperimentRun, LLMResponse
from ..db.queries import get_or_404
from ..db.schemas import (
    ExperimentLaunchRequest,
    ExternalTraceImportRequest,
    ProviderSettingsUpdate,
)
from ..engine.xgid import decode_xgid, encode_xgid
from ..evals.code_checks import run_code_checks
from ..evals.move_choice import score_move_choice
from ..prompts.templates import CHOOSE_MOVE, CHOOSE_MOVE_EXCLUDED_REPS
from ..runners.base import extract_think_tags, redact_secrets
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
    for key, value in req.model_dump(exclude_none=True).items():
        setattr(settings, key, value)
    return get_provider_settings()


@router.get("/omlx/models")
async def get_omlx_models(base_url: Optional[str] = Query(default=None)):
    return await discover_omlx_models(base_url=base_url)


def _session_factory(db: Session) -> sessionmaker:
    """Background jobs open their own sessions on the same database as the request."""
    return sessionmaker(bind=db.get_bind(), autocommit=False, autoflush=False)


def _response_stats(db: Session, run_ids: list[int]) -> dict[int, dict]:
    """Per-run response counts and totals, aggregated in SQL (the run list is polled during runs)."""
    if not run_ids:
        return {}
    rows = (
        db.query(
            LLMResponse.run_id,
            func.count(LLMResponse.id),
            func.sum(case((LLMResponse.code_eval_passed.is_(True), 1), else_=0)),
            func.sum(case((LLMResponse.error_message.isnot(None) & (LLMResponse.error_message != ""), 1), else_=0)),
            func.coalesce(func.sum(LLMResponse.tokens_per_sec), 0.0),
            func.coalesce(func.sum(LLMResponse.cost_usd), 0.0),
        )
        .filter(LLMResponse.run_id.in_(run_ids))
        .group_by(LLMResponse.run_id)
        .all()
    )
    first_error_ids = (
        db.query(func.min(LLMResponse.id))
        .filter(LLMResponse.run_id.in_(run_ids), LLMResponse.error_message.isnot(None), LLMResponse.error_message != "")
        .group_by(LLMResponse.run_id)
    )
    first_errors = dict(
        db.query(LLMResponse.run_id, LLMResponse.error_message).filter(LLMResponse.id.in_(first_error_ids)).all()
    )
    return {
        run_id: {
            "response_count": n,
            "code_eval_pass_count": int(passed or 0),
            "error_count": int(errors or 0),
            "first_error": first_errors.get(run_id),
            "avg_tps": round(float(tps_sum) / max(1, n), 1),
            "total_cost_usd": round(float(cost_sum), 4),
        }
        for run_id, n, passed, errors, tps_sum, cost_sum in rows
    }


_EMPTY_STATS = {
    "response_count": 0,
    "code_eval_pass_count": 0,
    "error_count": 0,
    "first_error": None,
    "avg_tps": 0.0,
    "total_cost_usd": 0.0,
}


def _serialize_run(r: ExperimentRun, total_items: int, stats: dict) -> dict:
    params = r.params
    n_samples = run_samples(r)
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
        "source_app": params.get("source_app"),
        "imported": bool(params.get("imported", False)),
        "status": r.status,
        "created_at": r.created_at.isoformat(),
        "total_items": total_items,
        "n_samples": n_samples,
        "expected_responses": total_items * n_samples,
        **stats,
    }


def _serialize_runs(db: Session, runs: list[ExperimentRun]) -> list[dict]:
    run_ids = [r.id for r in runs]
    totals = _item_counts(db, {r.benchmark_id for r in runs})
    stats = _response_stats(db, run_ids)
    # Error and code-check counts per run would tell a reviewer which model wrote a blinded response.
    blinded = runs_under_blind_review(db, run_ids)
    return [
        blind_run_aggregates(
            _serialize_run(r, totals.get(r.benchmark_id, 0), stats.get(r.id, _EMPTY_STATS)),
            hidden=r.id in blinded,
        )
        for r in runs
    ]


def _canonical_xgid(xgid: Optional[str]) -> Optional[str]:
    if not xgid or not xgid.strip():
        return None
    try:
        parsed = decode_xgid(xgid)
        board, cube_owner, score_p, score_o = parsed.on_roll_view()
        return encode_xgid(
            board=board,
            cube_value=parsed.cube_value,
            cube_owner=cube_owner,
            turn=1,
            dice=parsed.dice,
            score_player=score_p,
            score_opp=score_o,
            crawford=parsed.crawford,
            match_length=parsed.match_length,
            max_cube=parsed.max_cube,
        )
    except Exception:
        return xgid.strip()


def _item_counts(db: Session, benchmark_ids: set[int]) -> dict[int, int]:
    if not benchmark_ids:
        return {}
    rows = (
        db.query(BenchmarkItem.benchmark_id, func.count(BenchmarkItem.id))
        .filter(BenchmarkItem.benchmark_id.in_(benchmark_ids))
        .group_by(BenchmarkItem.benchmark_id)
        .all()
    )
    return {bid: 0 for bid in benchmark_ids} | dict(rows)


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
    return {"runs_created": len(runs), "runs": _serialize_runs(db, runs)}


@router.post("/import-traces")
def import_external_traces(req: ExternalTraceImportRequest, db: Session = Depends(get_db)):
    """Import finished LLM traces generated by an external system (e.g. NeonDojo) and score them."""
    get_or_404(db, Benchmark, req.benchmark_id, "Benchmark")

    if req.framing_mode == CHOOSE_MOVE:
        if req.prompt_mode != "position_only":
            raise HTTPException(
                status_code=422,
                detail="choose_move runs are position_only: engine analysis would reveal the best play",
            )
        if req.board_rep in CHOOSE_MOVE_EXCLUDED_REPS:
            raise HTTPException(
                status_code=422,
                detail=f"choose_move cannot use {req.board_rep}: that board format shows the target play",
            )

    bm_items = (
        db.query(BenchmarkItem)
        .filter(BenchmarkItem.benchmark_id == req.benchmark_id)
        .order_by(BenchmarkItem.id.asc())
        .all()
    )
    if not bm_items:
        raise HTTPException(status_code=422, detail="Benchmark has no items to match against")

    by_id = {it.id: it for it in bm_items}
    by_exact_xgid: dict[str, BenchmarkItem] = {}
    by_canon_xgid: dict[str, BenchmarkItem] = {}
    for it in bm_items:
        if it.position and it.position.xgid:
            raw_x = it.position.xgid.strip()
            by_exact_xgid.setdefault(raw_x, it)
            canon = _canonical_xgid(raw_x)
            if canon:
                by_canon_xgid.setdefault(canon, it)

    resolved: list[tuple[BenchmarkItem, object]] = []
    seen_keys: set[tuple[int, int]] = set()
    errors: list[str] = []

    for idx, trace in enumerate(req.traces):
        item: Optional[BenchmarkItem] = None
        if trace.benchmark_item_id is not None:
            item = by_id.get(trace.benchmark_item_id)
            if item is None:
                errors.append(
                    f"Trace #{idx}: benchmark_item_id={trace.benchmark_item_id} not found in benchmark {req.benchmark_id}"
                )
                continue
        elif trace.xgid:
            raw_x = trace.xgid.strip()
            item = by_exact_xgid.get(raw_x) or by_canon_xgid.get(_canonical_xgid(raw_x) or "")
            if item is None:
                errors.append(f"Trace #{idx}: xgid={raw_x!r} not found in benchmark {req.benchmark_id}")
                continue
        else:
            errors.append(f"Trace #{idx}: must provide either benchmark_item_id or xgid")
            continue

        key = (item.id, trace.sample_index)
        if key in seen_keys:
            errors.append(
                f"Trace #{idx}: duplicate entry for benchmark_item_id={item.id}, sample_index={trace.sample_index}"
            )
            continue
        seen_keys.add(key)
        resolved.append((item, trace))

    if errors:
        raise HTTPException(status_code=422, detail="; ".join(errors[:10]))

    item_counts = Counter(item.id for item, _ in resolved)
    max_sample_slot = max((trace.sample_index + 1 for _, trace in resolved), default=1)
    n_samples = max(1, max(item_counts.values(), default=1), max_sample_slot)

    source_app = req.source_app.strip()
    provider = (req.model_provider or source_app).strip() or source_app
    prompt_label = (req.prompt_label or "").strip() or None
    has_errors = any(bool(trace.error_message) for _, trace in resolved)

    run = ExperimentRun(
        benchmark_id=req.benchmark_id,
        model_provider=provider,
        model_id=req.model_id.strip(),
        prompt_mode=req.prompt_mode.strip(),
        board_rep=req.board_rep.strip(),
        framing_mode=req.framing_mode.strip(),
        params_json=json.dumps(
            {
                "source_app": source_app,
                "imported": True,
                "effort": req.effort,
                "prompt_label": prompt_label,
                "framing_override": CHOOSE_MOVE if req.framing_mode == CHOOSE_MOVE else None,
                "n_samples": n_samples,
                "metadata": req.metadata,
            }
        ),
        status="completed_with_errors" if has_errors else "completed",
    )
    db.add(run)
    db.flush()

    secrets = (
        settings.omlx_api_key,
        settings.openai_api_key,
        settings.anthropic_api_key,
        settings.gemini_api_key,
        settings.openrouter_api_key,
    )

    for item, trace in resolved:
        pos = item.position
        board = pos.board_state
        dice = pos.dice_pair or (0, 0)
        candidates = json.loads(pos.candidates_json or "[]")
        response_text, thinking_trace = extract_think_tags(trace.response_text, trace.thinking_trace)
        effective_framing = CHOOSE_MOVE if req.framing_mode == CHOOSE_MOVE else item.framing_mode

        move_choice = None
        checked_target: str | None = item.resolved_target
        if effective_framing == CHOOSE_MOVE:
            move_choice = score_move_choice(board, dice, candidates, response_text)
            checked_target = move_choice["chosen"]

        # Every imported response passes the exact same deterministic code checks before saving.
        code_eval = run_code_checks(
            board=board,
            dice=dice,
            target_move=checked_target,
            response_text=response_text,
            contrast_move=item.resolved_contrast if effective_framing != CHOOSE_MOVE else None,
        )
        clean_err = redact_secrets(trace.error_message, *secrets)

        db.add(
            LLMResponse(
                run_id=run.id,
                benchmark_item_id=item.id,
                sample_index=trace.sample_index,
                rendered_prompt_text=trace.rendered_prompt_text,
                rendered_image_path=None,
                response_text=response_text,
                thinking_trace=thinking_trace,
                code_eval_passed=bool(code_eval["passed"]) and not bool(clean_err),
                code_eval_json=json.dumps(code_eval),
                latency_ms=trace.latency_ms,
                tokens_per_sec=trace.tokens_per_sec,
                input_tokens=trace.input_tokens,
                output_tokens=trace.output_tokens,
                thinking_tokens=trace.thinking_tokens,
                cost_usd=trace.cost_usd,
                error_message=clean_err,
                move_choice_json=json.dumps(move_choice) if move_choice is not None else None,
            )
        )

    db.commit()
    db.refresh(run)
    return {
        "imported_traces": len(resolved),
        "run": _serialize_runs(db, [run])[0],
    }


@router.get("/runs")
def list_runs(benchmark_id: Optional[int] = Query(default=None), db: Session = Depends(get_db)):
    q = db.query(ExperimentRun).order_by(ExperimentRun.created_at.desc())
    if benchmark_id is not None:
        q = q.filter(ExperimentRun.benchmark_id == benchmark_id)
    return _serialize_runs(db, q.all())


def _get_run(db: Session, run_id: int) -> ExperimentRun:
    return get_or_404(db, ExperimentRun, run_id, "Experiment run")


@router.post("/runs/{run_id}/cancel")
def cancel_experiment_run(run_id: int, db: Session = Depends(get_db)):
    """Stop scheduling calls; responses already in flight are still stored."""
    run = _get_run(db, run_id)
    if run.status not in ("queued", "running"):
        raise HTTPException(status_code=409, detail=f"Run is {run.status}, not queued or running")
    cancel_run(db, run)
    return _serialize_runs(db, [run])[0]


@router.post("/runs/{run_id}/resume")
def resume_experiment_run(run_id: int, background: BackgroundTasks, db: Session = Depends(get_db)):
    """Re-queue a cancelled, interrupted or failed run; items that already have a response are skipped."""
    run = _get_run(db, run_id)
    if is_processing(run.id):
        raise HTTPException(status_code=409, detail="Run is still finishing its in-flight calls; try again shortly")
    if not requeue_run(db, run):
        raise HTTPException(status_code=409, detail=f"Run is {run.status}; only cancelled, interrupted or failed runs resume")
    background.add_task(process_runs, _session_factory(db), [run.id])
    return _serialize_runs(db, [run])[0]


@router.get("/renders/{filename}")
def get_rendered_board_image(filename: str):
    safe_name = Path(filename).name
    path = settings.renders_dir / safe_name
    if not path.exists():
        raise HTTPException(status_code=404, detail="Rendered board image not found")
    return FileResponse(path, media_type="image/png")
