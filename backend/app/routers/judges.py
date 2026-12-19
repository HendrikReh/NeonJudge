"""LLM-as-Judge API router: run binary judges, inspect prompts, and validate TPR/TNR by split."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..db.database import get_db
from ..db.models import FailureMode, LLMJudgeRun, ReviewSession
from ..db.schemas import LLMJudgeRunRequest
from ..evals.llm_judge import (
    build_default_judge_prompt,
    compute_judge_validation,
    execute_llm_judge_run,
)

router = APIRouter(prefix="/api/judges", tags=["judges"])


@router.get("/default-prompt")
def get_default_judge_prompt(
    failure_mode_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
):
    fm = None
    if failure_mode_id is not None:
        fm = db.query(FailureMode).filter(FailureMode.id == failure_mode_id).first()
        if not fm:
            raise HTTPException(status_code=404, detail="Failure mode not found")
    return {
        "failure_mode_id": failure_mode_id,
        "prompt_template": build_default_judge_prompt(fm),
    }


@router.get("/session/{session_id}")
def list_session_judge_runs(session_id: int, db: Session = Depends(get_db)):
    session = db.query(ReviewSession).filter(ReviewSession.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Review session not found")

    modes = {
        m.id: m
        for m in db.query(FailureMode).filter(FailureMode.benchmark_id == session.benchmark_id).all()
    }
    runs = (
        db.query(LLMJudgeRun)
        .filter(LLMJudgeRun.session_id == session_id)
        .order_by(LLMJudgeRun.created_at.desc())
        .all()
    )
    return [
        compute_judge_validation(jr, modes.get(jr.failure_mode_id) if jr.failure_mode_id else None)
        for jr in runs
    ]


@router.post("/run")
async def run_llm_judge(req: LLMJudgeRunRequest, db: Session = Depends(get_db)):
    try:
        jr = await execute_llm_judge_run(db, req)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    fm = (
        db.query(FailureMode).filter(FailureMode.id == jr.failure_mode_id).first()
        if jr.failure_mode_id
        else None
    )
    return compute_judge_validation(jr, fm)


@router.delete("/{judge_run_id}")
def delete_judge_run(judge_run_id: int, db: Session = Depends(get_db)):
    jr = db.query(LLMJudgeRun).filter(LLMJudgeRun.id == judge_run_id).first()
    if not jr:
        raise HTTPException(status_code=404, detail="Judge run not found")
    db.delete(jr)
    db.commit()
    return {"deleted": judge_run_id}
