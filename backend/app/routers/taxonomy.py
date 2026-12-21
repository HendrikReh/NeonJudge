"""Axial Coding Studio router: build emergent Failure Taxonomy from Open Coding notes."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db.database import get_db
from ..db.models import Benchmark, FailureMode, ResponseReview
from ..db.queries import benchmark_reviews, get_or_404
from ..db.schemas import AssignFailureModeRequest, FailureModeCreate, FailureModeUpdate
from ..evals.failure_modes import STARTER_MODES, existing_code

router = APIRouter(prefix="/api/taxonomy", tags=["taxonomy"])


@router.get("/{benchmark_id}")
def get_taxonomy_workspace(benchmark_id: int, db: Session = Depends(get_db)):
    get_or_404(db, Benchmark, benchmark_id, "Benchmark")

    modes = (
        db.query(FailureMode)
        .filter(FailureMode.benchmark_id == benchmark_id)
        .order_by(FailureMode.id.asc())
        .all()
    )

    reviews = benchmark_reviews(db, benchmark_id, with_evidence=True).all()

    counts: dict[int, int] = defaultdict(int)
    notes_out = []
    for rev in reviews:
        fm_ids: List[int] = json.loads(rev.failure_mode_ids_json or "[]")
        for fid in fm_ids:
            counts[int(fid)] += 1
        if rev.open_coding_note.strip() or rev.verdict == "fail" or rev.annotations:
            notes_out.append({
                "review_id": rev.id,
                "session_id": rev.session_id,
                "blind_alias": rev.blind_alias,
                "verdict": rev.verdict,
                "open_coding_note": rev.open_coding_note,
                "non_model_issue": rev.non_model_issue,
                "failure_mode_ids": fm_ids,
                "code_eval_passed": rev.response.code_eval_passed,
                "annotations": [
                    {"id": a.id, "selected_text": a.selected_text, "category": a.category, "comment": a.comment}
                    for a in rev.annotations
                ],
            })

    return {
        "benchmark_id": benchmark_id,
        "failure_modes": [
            {
                "id": m.id,
                "code": m.code,
                "name": m.name,
                "definition": m.definition,
                "severity": m.severity,
                "count": counts[m.id],
            }
            for m in modes
        ],
        "open_notes": notes_out,
        "total_labeled_traces": sum(1 for r in reviews if r.verdict is not None),
        "unclustered_failed_count": sum(
            1
            for r in reviews
            if r.verdict == "fail" and len(json.loads(r.failure_mode_ids_json or "[]")) == 0
        ),
    }


@router.post("/{benchmark_id}")
def create_failure_mode(benchmark_id: int, req: FailureModeCreate, db: Session = Depends(get_db)):
    get_or_404(db, Benchmark, benchmark_id, "Benchmark")
    code = re.sub(r"[^A-Z0-9_]+", "_", req.code.upper()).strip("_") or "CUSTOM_FAILURE"
    fm = FailureMode(
        benchmark_id=benchmark_id,
        code=code,
        name=req.name.strip(),
        definition=req.definition.strip(),
        severity=req.severity,
    )
    db.add(fm)
    db.commit()
    db.refresh(fm)
    return {
        "id": fm.id,
        "code": fm.code,
        "name": fm.name,
        "definition": fm.definition,
        "severity": fm.severity,
        "count": 0,
    }


@router.patch("/mode/{mode_id}")
def update_failure_mode(mode_id: int, req: FailureModeUpdate, db: Session = Depends(get_db)):
    fm = get_or_404(db, FailureMode, mode_id, "Failure mode")
    if req.code is not None:
        fm.code = re.sub(r"[^A-Z0-9_]+", "_", req.code.upper()).strip("_") or fm.code
    if req.name is not None:
        fm.name = req.name.strip()
    if req.definition is not None:
        fm.definition = req.definition.strip()
    if req.severity is not None:
        fm.severity = req.severity
    db.commit()
    db.refresh(fm)
    return {"id": fm.id, "code": fm.code, "name": fm.name, "definition": fm.definition, "severity": fm.severity}


@router.delete("/mode/{mode_id}")
def delete_failure_mode(mode_id: int, db: Session = Depends(get_db)):
    fm = get_or_404(db, FailureMode, mode_id, "Failure mode")
    # Reviews store mode ids as JSON and SQLite reuses freed ids: a leftover tag would move to the next new mode.
    for rev in benchmark_reviews(db, fm.benchmark_id):
        tags = json.loads(rev.failure_mode_ids_json or "[]")
        if mode_id in tags:
            rev.failure_mode_ids_json = json.dumps([t for t in tags if t != mode_id])
    db.delete(fm)
    db.commit()
    return {"deleted": mode_id}


@router.post("/{benchmark_id}/assign")
def assign_failure_mode(benchmark_id: int, req: AssignFailureModeRequest, db: Session = Depends(get_db)):
    fm = (
        db.query(FailureMode)
        .filter(FailureMode.id == req.failure_mode_id, FailureMode.benchmark_id == benchmark_id)
        .first()
    )
    if not fm:
        raise HTTPException(status_code=404, detail="Failure mode not found")

    updated = 0
    # Ids from another benchmark simply do not match.
    for rev in benchmark_reviews(db, benchmark_id).filter(ResponseReview.id.in_(req.review_ids)):
        cur = json.loads(rev.failure_mode_ids_json or "[]")
        if fm.id not in cur:
            cur.append(fm.id)
            rev.failure_mode_ids_json = json.dumps(cur)
            updated += 1
    db.commit()
    return {"assigned_count": updated, "failure_mode_id": fm.id}


@router.post("/{benchmark_id}/suggest-clusters")
def suggest_axial_clusters(benchmark_id: int, db: Session = Depends(get_db)):
    """
    Analyze Open Coding notes & inline annotations to propose candidate Failure Modes
    (human-in-the-loop Axial Coding: user accepts, edits, or rejects suggestions).
    """
    modes = {m.code: m for m in db.query(FailureMode).filter(FailureMode.benchmark_id == benchmark_id)}
    blobs = []
    for rev in benchmark_reviews(db, benchmark_id, with_evidence=True):
        parts = [rev.open_coding_note, *(f"{a.category} {a.comment} {a.selected_text}" for a in rev.annotations)]
        blobs.append((rev, " ".join(parts).lower()))

    suggestions = []
    for starter in STARTER_MODES:
        matched = [rev for rev, blob in blobs if any(kw in blob for kw in starter.keywords)]
        if not matched:
            continue
        # A benchmark may hold this concept under an older code: suggest that mode, not a duplicate.
        code = existing_code(starter, modes)
        shown = modes[code] if code else starter
        notes = [rev.open_coding_note.strip()[:140] for rev in matched if rev.open_coding_note.strip()]
        suggestions.append({
            "code": shown.code,
            "name": shown.name,
            "severity": shown.severity,
            "definition": shown.definition,
            "already_exists": code is not None,
            "matching_review_ids": [rev.id for rev in matched],
            "sample_notes": notes[:3],
        })

    return {"suggestions": suggestions}
