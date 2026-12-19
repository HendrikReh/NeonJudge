"""Axial Coding Studio router: build emergent Failure Taxonomy from Open Coding notes."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db.database import get_db
from ..db.models import Benchmark, FailureMode, ResponseReview, ReviewSession
from ..db.schemas import AssignFailureModeRequest, FailureModeCreate, FailureModeUpdate

router = APIRouter(prefix="/api/taxonomy", tags=["taxonomy"])


CLUSTER_HEURISTICS = [
    (
        "ILLEGAL_MOVE",
        "Suggests illegal or blocked move",
        "blocker",
        ["illegal", "blocked", "owns the", "occupied", "cannot move to", "impossible move"],
        "LLM proposes or analyzes a checker move that violates backgammon legality (blocked point or invalid dice sum).",
    ),
    (
        "BLOT_HALLUCINATION",
        "Hallucinates board state / blots",
        "blocker",
        ["zero blot", "no blot", "ghost", "hallucinat", "empty point", "covered", "still has", "wrong checker"],
        "LLM misreads checker counts, claims a broken point stays covered, or invents checkers on empty points.",
    ),
    (
        "PIP_SHOT_MATH",
        "Incorrect pip count or shot math",
        "blocker",
        ["pip", "shot", "direct", "combo", "out of 36", "math", "count"],
        "LLM states wrong pip counts, wrong pip differentials, or wrong return-shot probabilities.",
    ),
    (
        "SCORE_BLINDNESS",
        "Misses decisive match score / gammon leverage",
        "tolerable",
        ["gammon", "score", "dmp", "crawford", "away", "cube", "match"],
        "Explanation ignores a decisive match-score adjustment (e.g., Gammon-Go, Gammon-Save, DMP, or Crawford).",
    ),
    (
        "GENERIC_BOILERPLATE",
        "Generic backgammon clichés without concrete contrast",
        "tolerable",
        ["generic", "vague", "fluff", "cliché", "universally", "superficial", "doesn't contrast", "no contrast"],
        "Response recites generic backgammon maxims instead of comparing concrete candidate trade-offs.",
    ),
]


@router.get("/{benchmark_id}")
def get_taxonomy_workspace(benchmark_id: int, db: Session = Depends(get_db)):
    bm = db.query(Benchmark).filter(Benchmark.id == benchmark_id).first()
    if not bm:
        raise HTTPException(status_code=404, detail="Benchmark not found")

    modes = (
        db.query(FailureMode)
        .filter(FailureMode.benchmark_id == benchmark_id)
        .order_by(FailureMode.id.asc())
        .all()
    )

    sessions = db.query(ReviewSession).filter(ReviewSession.benchmark_id == benchmark_id).all()
    session_ids = [s.id for s in sessions]
    reviews = (
        db.query(ResponseReview)
        .filter(ResponseReview.session_id.in_(session_ids))
        .all()
        if session_ids
        else []
    )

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
    bm = db.query(Benchmark).filter(Benchmark.id == benchmark_id).first()
    if not bm:
        raise HTTPException(status_code=404, detail="Benchmark not found")
    code = re.sub(r"[^A-Z0-9_]+", "_", req.code.upper()).strip("_") or "CUSTOM_FAILURE"
    fm = FailureMode(
        benchmark_id=benchmark_id,
        code=code,
        name=req.name.strip(),
        definition=req.definition.strip(),
        severity=req.severity if req.severity in ("blocker", "tolerable") else "blocker",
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
    fm = db.query(FailureMode).filter(FailureMode.id == mode_id).first()
    if not fm:
        raise HTTPException(status_code=404, detail="Failure mode not found")
    if req.code is not None:
        fm.code = re.sub(r"[^A-Z0-9_]+", "_", req.code.upper()).strip("_") or fm.code
    if req.name is not None:
        fm.name = req.name.strip()
    if req.definition is not None:
        fm.definition = req.definition.strip()
    if req.severity is not None and req.severity in ("blocker", "tolerable"):
        fm.severity = req.severity
    db.commit()
    db.refresh(fm)
    return {"id": fm.id, "code": fm.code, "name": fm.name, "definition": fm.definition, "severity": fm.severity}


@router.delete("/mode/{mode_id}")
def delete_failure_mode(mode_id: int, db: Session = Depends(get_db)):
    fm = db.query(FailureMode).filter(FailureMode.id == mode_id).first()
    if not fm:
        raise HTTPException(status_code=404, detail="Failure mode not found")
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
    for rid in req.review_ids:
        rev = db.query(ResponseReview).filter(ResponseReview.id == rid).first()
        if not rev:
            continue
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
    existing_codes = {
        m.code
        for m in db.query(FailureMode).filter(FailureMode.benchmark_id == benchmark_id).all()
    }
    sessions = db.query(ReviewSession).filter(ReviewSession.benchmark_id == benchmark_id).all()
    session_ids = [s.id for s in sessions]
    reviews = (
        db.query(ResponseReview)
        .filter(ResponseReview.session_id.in_(session_ids))
        .all()
        if session_ids
        else []
    )

    suggestions = []
    for code, name, severity, keywords, definition in CLUSTER_HEURISTICS:
        matched_review_ids = []
        matched_excerpts = []
        for rev in reviews:
            blob = " ".join(
                [rev.open_coding_note]
                + [f"{a.category} {a.comment} {a.selected_text}" for a in rev.annotations]
            ).lower()
            if not blob.strip():
                continue
            if any(kw in blob for kw in keywords):
                matched_review_ids.append(rev.id)
                if rev.open_coding_note.strip():
                    matched_excerpts.append(rev.open_coding_note.strip()[:140])

        if matched_review_ids:
            suggestions.append({
                "code": code,
                "name": name,
                "severity": severity,
                "definition": definition,
                "already_exists": code in existing_codes,
                "matching_review_ids": matched_review_ids,
                "sample_notes": matched_excerpts[:3],
            })

    return {"suggestions": suggestions}
