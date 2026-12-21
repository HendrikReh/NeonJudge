"""Shared lookups: 404-or-row, and review sessions with their traces eagerly loaded."""

from __future__ import annotations

from typing import TypeVar

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import InstrumentedAttribute, Query, Session, selectinload

from .models import BenchmarkItem, LLMResponse, ResponseReview, ReviewSession

T = TypeVar("T")

# Everything analytics, exports, review payloads and the judge read per review, in a few IN-queries
# instead of several lazy loads per review.
_TRACE_RESPONSE = selectinload(ReviewSession.reviews).selectinload(ResponseReview.response)
SESSION_TRACE_OPTIONS = (
    _TRACE_RESPONSE.selectinload(LLMResponse.run),
    _TRACE_RESPONSE.selectinload(LLMResponse.benchmark_item).selectinload(BenchmarkItem.position),
    selectinload(ReviewSession.reviews).selectinload(ResponseReview.annotations),
)


def get_or_404(db: Session, model: type[T], obj_id: int, label: str) -> T:
    """Row by primary key, or HTTP 404 "<label> not found"."""
    obj = db.get(model, obj_id)
    if obj is None:
        raise HTTPException(status_code=404, detail=f"{label} not found")
    return obj


def count_by(db: Session, column: InstrumentedAttribute[int]) -> dict[int, int]:
    """Rows per value of a foreign key, e.g. positions per match, counted by SQLite."""
    return {key: n for key, n in db.execute(select(column, func.count()).group_by(column))}


def session_with_traces(db: Session, session_id: int) -> ReviewSession | None:
    return db.query(ReviewSession).options(*SESSION_TRACE_OPTIONS).filter(ReviewSession.id == session_id).first()


def session_with_traces_or_404(db: Session, session_id: int) -> ReviewSession:
    session = session_with_traces(db, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Review session not found")
    return session


def benchmark_reviews(db: Session, benchmark_id: int, *, with_evidence: bool = False) -> Query[ResponseReview]:
    """
    Every review of a benchmark, across its sessions. `with_evidence` also loads each review's
    annotations and its response's code-check result, in a few IN-queries instead of two per review.
    """
    q = (
        db.query(ResponseReview)
        .join(ReviewSession, ResponseReview.session_id == ReviewSession.id)
        .filter(ReviewSession.benchmark_id == benchmark_id)
        .order_by(ResponseReview.id.asc())
    )
    if with_evidence:
        q = q.options(
            selectinload(ResponseReview.annotations),
            selectinload(ResponseReview.response).load_only(LLMResponse.code_eval_passed),
        )
    return q
