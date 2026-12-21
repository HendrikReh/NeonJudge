"""Blinded Expert Review & Open Coding sessions with strict server-side identity stripping."""

from __future__ import annotations

import json
import random
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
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
from ..db.queries import get_or_404, session_with_traces_or_404
from ..db.schemas import (
    InlineAnnotationCreate,
    PositionRankingRequest,
    ReviewSessionCreate,
    ReviewUpdateRequest,
)
from ..db.serializers import utc_iso
from ..evals.code_checks import hover_spans
from .benchmarks import serialize_item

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
        "reviewed_at": utc_iso(rev.reviewed_at),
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
def list_sessions(benchmark_id: int | None = Query(default=None), db: Session = Depends(get_db)):
    q = db.query(ReviewSession).order_by(ReviewSession.created_at.desc())
    if benchmark_id is not None:
        q = q.filter(ReviewSession.benchmark_id == benchmark_id)
    tallies = {
        session_id: counts
        for session_id, *counts in db.execute(
            select(
                ResponseReview.session_id,
                func.count(),
                func.count(ResponseReview.verdict),  # skips NULL, i.e. unlabeled reviews
                func.count().filter(ResponseReview.verdict == "pass"),
            ).group_by(ResponseReview.session_id)
        )
    }
    out = []
    for s in q:
        total, labeled, passed = tallies.get(s.id, (0, 0, 0))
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
            "created_at": utc_iso(s.created_at),
        })
    return out


@router.post("/sessions")
def create_review_session(req: ReviewSessionCreate, db: Session = Depends(get_db)):
    get_or_404(db, Benchmark, req.benchmark_id, "Benchmark")

    run_id_filter: set[int] | None = None
    if req.run_ids is not None:
        run_id_filter = {int(rid) for rid in req.run_ids}
        if not run_id_filter:
            raise HTTPException(status_code=422, detail="run_ids must contain at least one experiment run ID.")

    seed = req.seed if req.seed is not None else random.randint(1, 999999)
    session = ReviewSession(
        benchmark_id=req.benchmark_id,
        name=req.name,
        blind_mode=req.blind_mode,
        reveal_policy=req.reveal_policy,
        seed=seed,
    )
    db.add(session)
    db.flush()

    # Only the ids: the responses hold full texts and thinking traces.
    responses = (
        select(LLMResponse.benchmark_item_id, LLMResponse.id)
        .join(BenchmarkItem, LLMResponse.benchmark_item_id == BenchmarkItem.id)
        .where(BenchmarkItem.benchmark_id == req.benchmark_id)
        .order_by(LLMResponse.benchmark_item_id, LLMResponse.id)
    )
    if run_id_filter is not None:
        responses = responses.where(LLMResponse.run_id.in_(run_id_filter))
    ids_by_item: dict[int, list[int]] = {}
    for item_id, response_id in db.execute(responses):
        ids_by_item.setdefault(item_id, []).append(response_id)

    # Deterministic per-position independent randomization of model aliases!
    total_created = 0
    for item_id, response_ids in ids_by_item.items():
        random.Random(seed * 10007 + item_id * 97).shuffle(response_ids)
        db.add_all(
            ResponseReview(session_id=session.id, response_id=response_id, blind_alias=_alias_label(idx))
            for idx, response_id in enumerate(response_ids)
        )
        total_created += len(response_ids)

    if run_id_filter is not None and total_created == 0:
        db.rollback()
        raise HTTPException(
            status_code=422,
            detail="No responses matched the requested run_ids for this benchmark.",
        )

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
    session = session_with_traces_or_404(db, session_id)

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

    reviews_by_item: dict[int, list[ResponseReview]] = {}
    for rev in session.reviews:
        reviews_by_item.setdefault(rev.response.benchmark_item_id, []).append(rev)

    items_payload = []
    for item in items:
        revs = sorted(reviews_by_item.get(item.id, []), key=lambda r: r.blind_alias)
        revealed = _is_item_revealed(session, item.id)
        items_payload.append({
            "item": serialize_item(item),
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
    rev = get_or_404(db, ResponseReview, review_id, "Review")

    grading_change = req.verdict is not None or req.checked_concepts is not None or req.rank_order is not None
    if grading_change and _grading_locked(rev.session, rev.response.benchmark_item_id):
        raise HTTPException(status_code=409, detail=POST_REVEAL_LOCK_DETAIL)

    if req.verdict is not None:
        if req.verdict == "":
            rev.verdict = None
        elif req.verdict in ("pass", "fail"):
            rev.verdict = req.verdict
            rev.reviewed_at = datetime.now(UTC)
        else:
            raise HTTPException(status_code=400, detail="verdict must be 'pass', 'fail', or empty")

    if req.open_coding_note is not None:
        rev.open_coding_note = req.open_coding_note
    if req.non_model_issue is not None:
        rev.non_model_issue = req.non_model_issue
    if req.failure_mode_ids is not None:
        known = {
            fid for (fid,) in db.query(FailureMode.id).filter(FailureMode.benchmark_id == rev.session.benchmark_id)
        }
        unknown = sorted(set(req.failure_mode_ids) - known)
        if unknown:
            raise HTTPException(status_code=422, detail=f"Failure modes not in this benchmark: {unknown}")
        rev.failure_mode_ids_json = json.dumps(req.failure_mode_ids)
    if req.checked_concepts is not None:
        rev.checked_concepts_json = json.dumps(req.checked_concepts)
    if req.rank_order is not None:
        rev.rank_order = req.rank_order

    return _saved_review(db, rev)


def _saved_review(db: Session, rev: ResponseReview) -> dict:
    """Commit and return the review as the page shows it, so the client need not reload the session."""
    db.commit()
    db.refresh(rev)
    return _serialize_review(rev, revealed=_is_item_revealed(rev.session, rev.response.benchmark_item_id))


@router.post("/{review_id}/annotations")
def add_inline_annotation(review_id: int, req: InlineAnnotationCreate, db: Session = Depends(get_db)):
    """Add an annotation and return its updated review."""
    rev = get_or_404(db, ResponseReview, review_id, "Review")
    anno = InlineAnnotation(
        review_id=review_id,
        start_offset=req.start_offset,
        end_offset=req.end_offset,
        selected_text=req.selected_text,
        category=req.category,
        comment=req.comment,
    )
    db.add(anno)
    return _saved_review(db, rev)


@router.delete("/annotations/{annotation_id}")
def delete_inline_annotation(annotation_id: int, db: Session = Depends(get_db)):
    """Delete an annotation and return its updated review."""
    anno = get_or_404(db, InlineAnnotation, annotation_id, "Annotation")
    rev = anno.review
    db.delete(anno)
    return _saved_review(db, rev)


@router.post("/sessions/{session_id}/items/{item_id}/rank")
def save_position_rankings(
    session_id: int,
    item_id: int,
    req: PositionRankingRequest,
    db: Session = Depends(get_db),
):
    session = get_or_404(db, ReviewSession, session_id, "Session")
    if _grading_locked(session, item_id):
        raise HTTPException(status_code=409, detail=POST_REVEAL_LOCK_DETAIL)
    """Save rankings and return the reviews they changed."""
    ranks = {entry.review_id: entry.rank_order for entry in req.rankings}
    reviews = (
        db.query(ResponseReview)
        .join(LLMResponse, ResponseReview.response_id == LLMResponse.id)
        .filter(
            ResponseReview.id.in_(ranks),
            ResponseReview.session_id == session_id,
            LLMResponse.benchmark_item_id == item_id,
        )
        .order_by(ResponseReview.id.asc())
        .all()
    )
    for rev in reviews:
        rev.rank_order = ranks[rev.id]
    db.commit()
    revealed = _is_item_revealed(session, item_id)
    return {"reviews": [_serialize_review(rev, revealed=revealed) for rev in reviews]}


@router.post("/sessions/{session_id}/items/{item_id}/reveal")
def reveal_position(session_id: int, item_id: int, db: Session = Depends(get_db)):
    session = get_or_404(db, ReviewSession, session_id, "Session")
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
    session = get_or_404(db, ReviewSession, session_id, "Session")
    session.status = "finalized"
    session.finalized_at = datetime.now(UTC)
    db.commit()
    return {"status": "finalized", "session_id": session_id}
