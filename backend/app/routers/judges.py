"""LLM-as-Judge API router: run binary judges, inspect prompts, and validate TPR/TNR by split."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..blinding import blind_judge_validation
from ..db.database import get_db
from ..db.models import FailureMode, LLMJudgeRun, ReviewSession
from ..db.queries import get_or_404, session_with_traces_or_404
from ..db.schemas import LLMJudgeRunRequest
from ..evals.llm_judge import (
    build_default_judge_prompt,
    compute_judge_validation,
    execute_llm_judge_run,
    summarize_session_judge_runs,
)

router = APIRouter(prefix="/api/judges", tags=["judges"])


@router.get("/default-prompt")
def get_default_judge_prompt(
    failure_mode_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
):
    fm = None
    if failure_mode_id is not None:
        fm = get_or_404(db, FailureMode, failure_mode_id, "Failure mode")
    return {
        "failure_mode_id": failure_mode_id,
        "prompt_template": build_default_judge_prompt(fm),
    }


@router.get("/session/{session_id}")
def list_session_judge_runs(session_id: int, db: Session = Depends(get_db)):
    session = session_with_traces_or_404(db, session_id)
    return blind_judge_validation(summarize_session_judge_runs(db, session), session)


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
    session = db.query(ReviewSession).filter(ReviewSession.id == jr.session_id).first()
    return blind_judge_validation(compute_judge_validation(jr, fm), session)


@router.delete("/{judge_run_id}")
def delete_judge_run(judge_run_id: int, db: Session = Depends(get_db)):
    jr = get_or_404(db, LLMJudgeRun, judge_run_id, "Judge run")
    db.delete(jr)
    db.commit()
    return {"deleted": judge_run_id}
