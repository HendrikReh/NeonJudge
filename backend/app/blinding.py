"""
Session-level blinding for endpoints outside the review payload (NeonJudge-xn1.18).

While a blind review session is not finalized, nothing may pair a review, response or
grade with the model, provider or prompt configuration that produced it. Analytics and
LLM-judge results stay available in model-free form; exports wait for finalize.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .db.models import LLMResponse, ResponseReview, ReviewSession

# Fields that identify (or group responses by) the model / run configuration.
IDENTITY_KEYS = frozenset(
    {
        "model_id",
        "model_provider",
        "prompt_mode",
        "board_rep",
        "framing_mode",
        "prompt_label",
        "response_id",
        "tokens_per_sec",
        "by_model",
    }
)
# Analytics sections that are per model or per run configuration.
MODEL_LEVEL_SECTIONS = (
    "leaderboard",
    "representation_ablation",
    "prompt_mode_ablation",
    "prompt_version_ablation",
    "archetype_matrix",
)

# Per-run aggregates of the experiment run list that pair with what an unrevealed review shows:
# its provider-error notice (error_count, first_error) and its code-check badge (code_eval_pass_count).
# run_error is free text that can quote a response or a provider.
RUN_PAIRABLE_FIELDS = ("error_count", "first_error", "code_eval_pass_count", "run_error")

EXPORT_LOCK_DETAIL = (
    "This blind review session is not finalized. Exports contain model identities, "
    "so they are available once the session is finalized."
)


def identities_hidden(session: ReviewSession) -> bool:
    """True while a blind session is open: model identities must not reach the reviewer."""
    return bool(session.blind_mode) and session.status != "finalized"


def _strip_identity(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _strip_identity(v) for k, v in value.items() if k not in IDENTITY_KEYS}
    if isinstance(value, list):
        return [_strip_identity(v) for v in value]
    return value


def blind_session_analytics(payload: dict, session: ReviewSession) -> dict:
    """Session analytics with model-level sections emptied and identity fields removed while hidden."""
    hidden = identities_hidden(session)
    if not hidden:
        return {**payload, "identities_hidden": False}
    redacted = _strip_identity(payload)
    for section in MODEL_LEVEL_SECTIONS:
        redacted[section] = []
    redacted["identities_hidden"] = True
    return redacted


def blind_judge_validation(payload: Any, session: ReviewSession) -> Any:
    """LLM-judge validation (one run or a list) without model identity while the session is hidden."""
    return _strip_identity(payload) if identities_hidden(session) else payload


def runs_under_blind_review(db: Session, run_ids: list[int]) -> set[int]:
    """Runs among `run_ids` with a response under review in a blind session that is not finalized."""
    if not run_ids:
        return set()
    rows = (
        db.query(LLMResponse.run_id)
        .join(ResponseReview, ResponseReview.response_id == LLMResponse.id)
        .join(ReviewSession, ReviewSession.id == ResponseReview.session_id)
        .filter(
            LLMResponse.run_id.in_(run_ids),
            ReviewSession.blind_mode.is_(True),
            ReviewSession.status != "finalized",
        )
        .distinct()
        .all()
    )
    return {run_id for (run_id,) in rows}


def blind_run_aggregates(run: dict, hidden: bool) -> dict:
    """A serialized experiment run with review-pairable aggregates nulled while a blind session is open."""
    if not hidden:
        return {**run, "aggregates_hidden": False}
    return {**run, **{field: None for field in RUN_PAIRABLE_FIELDS}, "aggregates_hidden": True}


def require_identities_visible(session: ReviewSession) -> None:
    """Exports carry full identities: refuse them for an open blind session."""
    if identities_hidden(session):
        raise HTTPException(status_code=403, detail=EXPORT_LOCK_DETAIL)
