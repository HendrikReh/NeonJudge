"""Blinded Expert Review & Open Coding sessions with strict server-side identity stripping."""

from __future__ import annotations

import json
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..db.database import get_db
from ..db.models import (
    Benchmark,
    BenchmarkItem,
    FailureMode,
    InlineAnnotation,
    LLMResponse,
    ResponseReview,
    ReviewSession,
)
from ..db.schemas import (
    InlineAnnotationCreate,
    PositionRankingRequest,
    ReviewSessionCreate,
    ReviewUpdateRequest,
)
from ..evals.code_checks import hover_spans
from .benchmarks import _serialize_item

router = APIRouter(prefix="/api/reviews", tags=["reviews"])


def _alias_label(idx: int) -> str:
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    if idx < len(letters):
        return f"Response {letters[idx]}"
    return f"Response {idx + 1}"


def _is_item_revealed(session: ReviewSession, item_id: int) -> bool:
    if not session.blind_mode:
        return True
    if session.status == "finalized":
        return True
    if session.reveal_policy == "strict_blind":
        return False
    revealed_ids = set(json.loads(session.revealed_items_json or "[]"))
    return item_id in revealed_ids


HIDDEN_ERROR_MESSAGE = "Provider error (details hidden until reveal)."
POST_REVEAL_LOCK_DETAIL = (
    "Grading is locked for this position: identities were revealed. "
    "Verdicts, gold-concept checks and rankings cannot change after reveal; "
    "notes and failure modes stay editable."
)


def _grading_locked(session: ReviewSession, item_id: int) -> bool:
    """Blind sessions freeze grading fields once a position's identities are visible."""
    return bool(session.blind_mode) and _is_item_revealed(session, item_id)


def _serialize_review(rev: ResponseReview, revealed: bool) -> dict:
    resp = rev.response
    run = resp.run
    code_eval = json.loads(resp.code_eval_json or "{}")
    item = resp.benchmark_item
    pos = item.position
    # Blind move selection: the model's own play (shown on its MOVE: line) is what its prose explains.
    move_choice = json.loads(resp.move_choice_json) if resp.move_choice_json else None
    explained = (move_choice.get("chosen") or "") if move_choice else item.resolved_target
    # Computed from text + position only (no run identity), so safe before reveal.
    move_spans = hover_spans(pos.board_state, pos.dice_pair or (0, 0), explained, resp.response_text or "")
    img_url = f"/api/experiments/renders/{Path(resp.rendered_image_path).name}" if resp.rendered_image_path else None

    payload = {
        "review_id": rev.id,
        "benchmark_item_id": resp.benchmark_item_id,
        "blind_alias": rev.blind_alias,
        "revealed": revealed,
        "response_text": resp.response_text,
        "code_eval_passed": resp.code_eval_passed,
        "code_eval": code_eval,
        "move_spans": move_spans,
        # Scored from the response's own MOVE: line, which the reviewer reads anyway.
        "move_choice": move_choice,
        "verdict": rev.verdict,
        "open_coding_note": rev.open_coding_note,
        "non_model_issue": rev.non_model_issue,
        "failure_mode_ids": json.loads(rev.failure_mode_ids_json or "[]"),
        "checked_concepts": json.loads(rev.checked_concepts_json or "[]"),
        "rank_order": rev.rank_order,
        "reviewed_at": rev.reviewed_at.isoformat() if rev.reviewed_at else None,
        "annotations": [
            {
                "id": a.id,
                "start_offset": a.start_offset,
                "end_offset": a.end_offset,
                "selected_text": a.selected_text,
                "category": a.category,
                "comment": a.comment,
            }
            for a in rev.annotations
        ],
    }

    # Everything from which model, provider, prompt_mode or board_rep can be inferred.
    # response_id is sequential per run, so it groups responses by model across positions;
    # the rendered prompt shows engine data (prompt_mode) and board format (board_rep);
    # the image implies vision_png; thinking traces and provider errors hint at the model.
    identity = {
        "response_id": resp.id,
        "model_provider": run.model_provider,
        "model_id": run.model_label,
        "prompt_mode": run.prompt_mode,
        "board_rep": run.board_rep,
        "framing_mode": run.framing_mode,
        "rendered_prompt_text": resp.rendered_prompt_text,
        "rendered_image_url": img_url,
        "thinking_trace": resp.thinking_trace,
        "latency_ms": resp.latency_ms,
        "tokens_per_sec": resp.tokens_per_sec,
        "input_tokens": resp.input_tokens,
        "output_tokens": resp.output_tokens,
        "thinking_tokens": resp.thinking_tokens,
        "cost_usd": resp.cost_usd,
    }
    if revealed:
        payload.update(identity)
        payload["error_message"] = resp.error_message
    else:
        payload.update({k: None for k in identity})
        payload["error_message"] = HIDDEN_ERROR_MESSAGE if resp.error_message else None

    return payload


@router.get("/sessions")
def list_sessions(benchmark_id: Optional[int] = Query(default=None), db: Session = Depends(get_db)):
    q = db.query(ReviewSession).order_by(ReviewSession.created_at.desc())
    if benchmark_id is not None:
        q = q.filter(ReviewSession.benchmark_id == benchmark_id)
    sessions = q.all()
    out = []
    for s in sessions:
        total = len(s.reviews)
        labeled = sum(1 for r in s.reviews if r.verdict is not None)
        passed = sum(1 for r in s.reviews if r.verdict == "pass")
        out.append({
            "id": s.id,
            "benchmark_id": s.benchmark_id,
            "name": s.name,
            "blind_mode": s.blind_mode,
            "reveal_policy": s.reveal_policy,
            "status": s.status,
            "total_traces": total,
            "labeled_traces": labeled,
            "human_pass_count": passed,
            "created_at": s.created_at.isoformat(),
        })
    return out


@router.post("/sessions")
def create_review_session(req: ReviewSessionCreate, db: Session = Depends(get_db)):
    bm = db.query(Benchmark).filter(Benchmark.id == req.benchmark_id).first()
    if not bm:
        raise HTTPException(status_code=404, detail="Benchmark not found")

    seed = req.seed if req.seed is not None else random.randint(1, 999999)
    session = ReviewSession(
        benchmark_id=req.benchmark_id,
        name=req.name,
        blind_mode=req.blind_mode,
        reveal_policy=req.reveal_policy if req.reveal_policy in ("per_position", "strict_blind") else "per_position",
        seed=seed,
    )
    db.add(session)
    db.flush()

    # Deterministic per-position independent randomization of model aliases!
    items = (
        db.query(BenchmarkItem)
        .filter(BenchmarkItem.benchmark_id == req.benchmark_id)
        .order_by(BenchmarkItem.id.asc())
        .all()
    )
    total_created = 0
    for item in items:
        responses = (
            db.query(LLMResponse)
            .filter(LLMResponse.benchmark_item_id == item.id)
            .order_by(LLMResponse.id.asc())
            .all()
        )
        rng = random.Random(seed * 10007 + item.id * 97)
        shuffled = list(responses)
        rng.shuffle(shuffled)
        for idx, resp in enumerate(shuffled):
            db.add(
                ResponseReview(
                    session_id=session.id,
                    response_id=resp.id,
                    blind_alias=_alias_label(idx),
                )
            )
            total_created += 1

    db.commit()
    db.refresh(session)
    return {
        "id": session.id,
        "benchmark_id": session.benchmark_id,
        "name": session.name,
        "blind_mode": session.blind_mode,
        "reveal_policy": session.reveal_policy,
        "seed": session.seed,
        "total_traces": total_created,
    }


@router.get("/sessions/{session_id}")
def get_review_session(session_id: int, db: Session = Depends(get_db)):
    session = db.query(ReviewSession).filter(ReviewSession.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Review session not found")

    items = (
        db.query(BenchmarkItem)
        .filter(BenchmarkItem.benchmark_id == session.benchmark_id)
        .order_by(BenchmarkItem.id.asc())
        .all()
    )
    modes = (
        db.query(FailureMode)
        .filter(FailureMode.benchmark_id == session.benchmark_id)
        .order_by(FailureMode.id.asc())
        .all()
    )

    reviews_by_item: dict[int, List[ResponseReview]] = {}
    for rev in session.reviews:
        reviews_by_item.setdefault(rev.response.benchmark_item_id, []).append(rev)

    items_payload = []
    for item in items:
        revs = sorted(reviews_by_item.get(item.id, []), key=lambda r: r.blind_alias)
        revealed = _is_item_revealed(session, item.id)
        items_payload.append({
            "item": _serialize_item(item),
            "revealed": revealed,
            "reviews": [_serialize_review(r, revealed=revealed) for r in revs],
        })

    total_traces = len(session.reviews)
    labeled_traces = sum(1 for r in session.reviews if r.verdict is not None)
    return {
        "id": session.id,
        "benchmark_id": session.benchmark_id,
        "name": session.name,
        "blind_mode": session.blind_mode,
        "reveal_policy": session.reveal_policy,
        "status": session.status,
        "total_traces": total_traces,
        "labeled_traces": labeled_traces,
        "open_coding_target": 30,
        "failure_modes": [
            {"id": m.id, "code": m.code, "name": m.name, "definition": m.definition, "severity": m.severity}
            for m in modes
        ],
        "items": items_payload,
    }


@router.patch("/{review_id}")
def update_review(review_id: int, req: ReviewUpdateRequest, db: Session = Depends(get_db)):
    rev = db.query(ResponseReview).filter(ResponseReview.id == review_id).first()
    if not rev:
        raise HTTPException(status_code=404, detail="Review not found")

    grading_change = req.verdict is not None or req.checked_concepts is not None or req.rank_order is not None
    if grading_change and _grading_locked(rev.session, rev.response.benchmark_item_id):
        raise HTTPException(status_code=409, detail=POST_REVEAL_LOCK_DETAIL)

    if req.verdict is not None:
        if req.verdict == "":
            rev.verdict = None
        elif req.verdict in ("pass", "fail"):
            rev.verdict = req.verdict
            rev.reviewed_at = datetime.now(timezone.utc)
        else:
            raise HTTPException(status_code=400, detail="verdict must be 'pass', 'fail', or empty")

    if req.open_coding_note is not None:
        rev.open_coding_note = req.open_coding_note
    if req.non_model_issue is not None:
        rev.non_model_issue = req.non_model_issue
    if req.failure_mode_ids is not None:
        rev.failure_mode_ids_json = json.dumps(req.failure_mode_ids)
    if req.checked_concepts is not None:
        rev.checked_concepts_json = json.dumps(req.checked_concepts)
    if req.rank_order is not None:
        rev.rank_order = req.rank_order

    db.commit()
    db.refresh(rev)
    revealed = _is_item_revealed(rev.session, rev.response.benchmark_item_id)
    return _serialize_review(rev, revealed=revealed)


@router.post("/{review_id}/annotations")
def add_inline_annotation(review_id: int, req: InlineAnnotationCreate, db: Session = Depends(get_db)):
    rev = db.query(ResponseReview).filter(ResponseReview.id == review_id).first()
    if not rev:
        raise HTTPException(status_code=404, detail="Review not found")
    anno = InlineAnnotation(
        review_id=review_id,
        start_offset=req.start_offset,
        end_offset=req.end_offset,
        selected_text=req.selected_text,
        category=req.category,
        comment=req.comment,
    )
    db.add(anno)
    db.commit()
    db.refresh(anno)
    return {
        "id": anno.id,
        "review_id": anno.review_id,
        "start_offset": anno.start_offset,
        "end_offset": anno.end_offset,
        "selected_text": anno.selected_text,
        "category": anno.category,
        "comment": anno.comment,
    }


@router.delete("/annotations/{annotation_id}")
def delete_inline_annotation(annotation_id: int, db: Session = Depends(get_db)):
    anno = db.query(InlineAnnotation).filter(InlineAnnotation.id == annotation_id).first()
    if not anno:
        raise HTTPException(status_code=404, detail="Annotation not found")
    db.delete(anno)
    db.commit()
    return {"deleted": annotation_id}


@router.post("/sessions/{session_id}/items/{item_id}/rank")
def save_position_rankings(
    session_id: int,
    item_id: int,
    req: PositionRankingRequest,
    db: Session = Depends(get_db),
):
    session = db.query(ReviewSession).filter(ReviewSession.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    if _grading_locked(session, item_id):
        raise HTTPException(status_code=409, detail=POST_REVEAL_LOCK_DETAIL)
    for entry in req.rankings:
        rev = (
            db.query(ResponseReview)
            .filter(ResponseReview.id == entry.review_id, ResponseReview.session_id == session_id)
            .first()
        )
        if rev and rev.response.benchmark_item_id == item_id:
            rev.rank_order = entry.rank_order
    db.commit()
    return {"ok": True}


@router.post("/sessions/{session_id}/items/{item_id}/reveal")
def reveal_position(session_id: int, item_id: int, db: Session = Depends(get_db)):
    session = db.query(ReviewSession).filter(ReviewSession.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.reveal_policy == "strict_blind" and session.status != "finalized":
        raise HTTPException(
            status_code=403,
            detail="Session is in Strict Blind mode. Finalize the entire session to reveal identities.",
        )
    revealed_ids = set(json.loads(session.revealed_items_json or "[]"))
    revealed_ids.add(item_id)
    session.revealed_items_json = json.dumps(sorted(revealed_ids))
    db.commit()
    return {"revealed": True, "item_id": item_id}


@router.post("/sessions/{session_id}/finalize")
def finalize_session(session_id: int, db: Session = Depends(get_db)):
    session = db.query(ReviewSession).filter(ReviewSession.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    session.status = "finalized"
    session.finalized_at = datetime.now(timezone.utc)
    db.commit()
    return {"status": "finalized", "session_id": session_id}
