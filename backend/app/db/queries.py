"""Shared lookups: 404-or-row, and review sessions with their traces eagerly loaded."""

from __future__ import annotations

from typing import Optional, TypeVar

from fastapi import HTTPException
from sqlalchemy.orm import Session, selectinload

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


def session_with_traces(db: Session, session_id: int) -> Optional[ReviewSession]:
    return db.query(ReviewSession).options(*SESSION_TRACE_OPTIONS).filter(ReviewSession.id == session_id).first()


def session_with_traces_or_404(db: Session, session_id: int) -> ReviewSession:
    session = session_with_traces(db, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Review session not found")
    return session
