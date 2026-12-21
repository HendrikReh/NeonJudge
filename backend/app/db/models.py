"""SQLAlchemy ORM models aligned with Hamel Husain's Evals FAQ (Binary Pass/Fail, Open->Axial Coding, Code Evals, Train/Dev/Test splits)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Optional, Tuple

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Match(Base):
    __tablename__ = "matches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    format: Mapped[str] = mapped_column(String(16), nullable=False)
    player_a: Mapped[str] = mapped_column(String(128), default="Player 1")
    player_b: Mapped[str] = mapped_column(String(128), default="Player 2")
    match_length: Mapped[int] = mapped_column(Integer, default=0)
    imported_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    raw_metadata_json: Mapped[str] = mapped_column(Text, default="{}")

    positions: Mapped[list["Position"]] = relationship(back_populates="match", cascade="all, delete-orphan")


class Position(Base):
    __tablename__ = "positions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), index=True)
    game_num: Mapped[int] = mapped_column(Integer, default=1)
    move_num: Mapped[int] = mapped_column(Integer, default=1)
    player_name: Mapped[str] = mapped_column(String(128), default="Player 1")
    xgid: Mapped[str] = mapped_column(String(128), nullable=False)
    board_json: Mapped[str] = mapped_column(Text, nullable=False)
    dice: Mapped[str] = mapped_column(String(8), nullable=False)
    match_length: Mapped[int] = mapped_column(Integer, default=0)
    away_player: Mapped[int] = mapped_column(Integer, default=0)
    away_opp: Mapped[int] = mapped_column(Integer, default=0)
    crawford: Mapped[bool] = mapped_column(Boolean, default=False)
    cube_value: Mapped[int] = mapped_column(Integer, default=1)
    cube_owner: Mapped[int] = mapped_column(Integer, default=0)
    recorded_move: Mapped[str] = mapped_column(String(64), nullable=False)
    best_move: Mapped[str | None] = mapped_column(String(64), nullable=True)
    equity_loss: Mapped[float | None] = mapped_column(Float, nullable=True)
    legal_move_count: Mapped[int] = mapped_column(Integer, default=1)
    candidates_json: Mapped[str] = mapped_column(Text, default="[]")
    analysis_source: Mapped[str] = mapped_column(String(32), default="none")

    match: Mapped["Match"] = relationship(back_populates="positions")
    benchmark_items: Mapped[list["BenchmarkItem"]] = relationship(back_populates="position", cascade="all, delete-orphan")

    @property
    def board_state(self):
        """Stored board as a BoardState (player-on-roll perspective)."""
        from ..engine.board import BoardState

        return BoardState.from_dict(json.loads(self.board_json))

    @property
    def dice_pair(self) -> Optional[Tuple[int, int]]:
        """Dice as (d1, d2), or None when the position has no roll (e.g. a cube decision)."""
        parts = [int(x) for x in self.dice.split("-") if x.isdigit()]
        return (parts[0], parts[1]) if len(parts) == 2 else None


class Benchmark(Base):
    __tablename__ = "benchmarks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    items: Mapped[list["BenchmarkItem"]] = relationship(back_populates="benchmark", cascade="all, delete-orphan")
    runs: Mapped[list["ExperimentRun"]] = relationship(back_populates="benchmark", cascade="all, delete-orphan")
    sessions: Mapped[list["ReviewSession"]] = relationship(back_populates="benchmark", cascade="all, delete-orphan")
    failure_modes: Mapped[list["FailureMode"]] = relationship(back_populates="benchmark", cascade="all, delete-orphan")


class BenchmarkItem(Base):
    __tablename__ = "benchmark_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    benchmark_id: Mapped[int] = mapped_column(ForeignKey("benchmarks.id", ondelete="CASCADE"), index=True)
    position_id: Mapped[int] = mapped_column(ForeignKey("positions.id", ondelete="CASCADE"), index=True)
    framing_mode: Mapped[str] = mapped_column(String(32), default="contrast")  # 'single_best' | 'contrast'
    dataset_split: Mapped[str] = mapped_column(String(16), default="dev")  # 'train' | 'dev' | 'test'
    target_move: Mapped[str | None] = mapped_column(String(64), nullable=True)
    contrast_move: Mapped[str | None] = mapped_column(String(64), nullable=True)
    archetype_tags_json: Mapped[str] = mapped_column(Text, default="[]")
    gold_checklist_json: Mapped[str] = mapped_column(Text, default="[]")
    expert_reference_note: Mapped[str] = mapped_column(Text, default="")

    benchmark: Mapped["Benchmark"] = relationship(back_populates="items")
    position: Mapped["Position"] = relationship(back_populates="benchmark_items")
    responses: Mapped[list["LLMResponse"]] = relationship(back_populates="benchmark_item", cascade="all, delete-orphan")

    @property
    def resolved_target(self) -> str:
        """The move an experiment prompts and scores: curated target, else engine best, else the recorded play."""
        return self.target_move or self.position.best_move or self.position.recorded_move

    @property
    def resolved_contrast(self) -> Optional[str]:
        """The move the target is compared with: curated contrast, else the first other engine candidate."""
        if self.contrast_move:
            return self.contrast_move
        candidates = json.loads(self.position.candidates_json or "[]")
        if len(candidates) < 2:
            return None
        return next((c["move"] for c in candidates if c["move"] != self.resolved_target), None)


class FailureMode(Base):
    """Emergent failure taxonomy categories discovered during Axial Coding."""

    __tablename__ = "failure_modes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    benchmark_id: Mapped[int] = mapped_column(ForeignKey("benchmarks.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    definition: Mapped[str] = mapped_column(Text, default="")
    severity: Mapped[str] = mapped_column(String(16), default="blocker")  # 'blocker' | 'tolerable'
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    benchmark: Mapped["Benchmark"] = relationship(back_populates="failure_modes")


class ExperimentRun(Base):
    __tablename__ = "experiment_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    benchmark_id: Mapped[int] = mapped_column(ForeignKey("benchmarks.id", ondelete="CASCADE"), index=True)
    model_provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model_id: Mapped[str] = mapped_column(String(160), nullable=False)
    prompt_mode: Mapped[str] = mapped_column(String(32), default="position_only")
    board_rep: Mapped[str] = mapped_column(String(32), default="structured_xgid")
    framing_mode: Mapped[str] = mapped_column(String(32), default="contrast")
    params_json: Mapped[str] = mapped_column(Text, default="{}")
    status: Mapped[str] = mapped_column(String(32), default="completed")
    # Why a `failed` run stopped (redacted). Provider errors are stored per response instead.
    run_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    benchmark: Mapped["Benchmark"] = relationship(back_populates="runs")
    responses: Mapped[list["LLMResponse"]] = relationship(back_populates="run", cascade="all, delete-orphan")

    @property
    def params(self) -> dict:
        """Launch parameters, parsed once per params_json value (analytics reads them per review)."""
        cached = self.__dict__.get("_params_cache")
        if cached is None or cached[0] is not self.params_json:
            cached = (self.params_json, json.loads(self.params_json or "{}"))
            self.__dict__["_params_cache"] = cached
        return cached[1]

    @property
    def effort(self) -> Optional[str]:
        return self.params.get("effort")

    @property
    def model_label(self) -> str:
        """The model as analytics and reports group it: effort is part of the configuration."""
        return f"{self.model_id} · effort {self.effort}" if self.effort else self.model_id

    @property
    def prompt_snapshot(self) -> Optional[dict]:
        """The prompt version this run was launched with, copied in so deleting the template changes nothing."""
        return self.params.get("prompt")

    @property
    def prompt_label(self) -> str:
        snap = self.prompt_snapshot
        if snap:
            return f"{snap['name']} v{snap['version']}"
        custom = (self.params.get("prompt_label") or "").strip()
        return custom or "built-in"


class PromptTemplate(Base):
    """One immutable version of a named checkerplay prompt. Editing saves a new version."""

    __tablename__ = "prompt_templates"
    __table_args__ = (UniqueConstraint("name", "version", name="uq_prompt_name_version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    notes: Mapped[str] = mapped_column(Text, default="")
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    choose_system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    task_single: Mapped[str] = mapped_column(Text, nullable=False)
    task_contrast: Mapped[str] = mapped_column(Text, nullable=False)
    task_choose: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    @property
    def label(self) -> str:
        return f"{self.name} v{self.version}"


class LLMResponse(Base):
    __tablename__ = "llm_responses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("experiment_runs.id", ondelete="CASCADE"), index=True)
    benchmark_item_id: Mapped[int] = mapped_column(ForeignKey("benchmark_items.id", ondelete="CASCADE"), index=True)
    # 0-based repeat of the same (run, item): runs with n_samples > 1 sample each item several times.
    sample_index: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    rendered_prompt_text: Mapped[str] = mapped_column(Text, default="")
    rendered_image_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    response_text: Mapped[str] = mapped_column(Text, default="")
    thinking_trace: Mapped[str | None] = mapped_column(Text, nullable=True)
    code_eval_passed: Mapped[bool] = mapped_column(Boolean, default=True)
    code_eval_json: Mapped[str] = mapped_column(Text, default="{}")
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    tokens_per_sec: Mapped[float] = mapped_column(Float, default=0.0)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    thinking_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    # choose_move runs only: the chosen play scored by equity loss (evals/move_choice.py).
    move_choice_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    run: Mapped["ExperimentRun"] = relationship(back_populates="responses")
    benchmark_item: Mapped["BenchmarkItem"] = relationship(back_populates="responses")
    reviews: Mapped[list["ResponseReview"]] = relationship(back_populates="response", cascade="all, delete-orphan")


class ReviewSession(Base):
    __tablename__ = "review_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    benchmark_id: Mapped[int] = mapped_column(ForeignKey("benchmarks.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200), default="Expert Error Analysis Session")
    blind_mode: Mapped[bool] = mapped_column(Boolean, default=True)
    reveal_policy: Mapped[str] = mapped_column(String(32), default="per_position")  # 'per_position' | 'strict_blind'
    seed: Mapped[int] = mapped_column(Integer, default=42)
    revealed_items_json: Mapped[str] = mapped_column(Text, default="[]")
    status: Mapped[str] = mapped_column(String(32), default="in_progress")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    benchmark: Mapped["Benchmark"] = relationship(back_populates="sessions")
    reviews: Mapped[list["ResponseReview"]] = relationship(back_populates="session", cascade="all, delete-orphan")


class ResponseReview(Base):
    """Binary Pass/Fail verdict + Open Coding journal + Axial Coding emergent taxonomy tags."""

    __tablename__ = "response_reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("review_sessions.id", ondelete="CASCADE"), index=True)
    response_id: Mapped[int] = mapped_column(ForeignKey("llm_responses.id", ondelete="CASCADE"), index=True)
    blind_alias: Mapped[str] = mapped_column(String(64), nullable=False)
    verdict: Mapped[str | None] = mapped_column(String(16), nullable=True)  # 'pass' | 'fail' | None
    open_coding_note: Mapped[str] = mapped_column(Text, default="")
    non_model_issue: Mapped[bool] = mapped_column(Boolean, default=False)
    failure_mode_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    checked_concepts_json: Mapped[str] = mapped_column(Text, default="[]")
    rank_order: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    session: Mapped["ReviewSession"] = relationship(back_populates="reviews")
    response: Mapped["LLMResponse"] = relationship(back_populates="reviews")
    annotations: Mapped[list["InlineAnnotation"]] = relationship(back_populates="review", cascade="all, delete-orphan")


class InlineAnnotation(Base):
    __tablename__ = "inline_annotations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    review_id: Mapped[int] = mapped_column(ForeignKey("response_reviews.id", ondelete="CASCADE"), index=True)
    start_offset: Mapped[int] = mapped_column(Integer, default=0)
    end_offset: Mapped[int] = mapped_column(Integer, default=0)
    selected_text: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    comment: Mapped[str] = mapped_column(Text, default="")

    review: Mapped["ResponseReview"] = relationship(back_populates="annotations")


class LLMJudgeRun(Base):
    """Binary LLM-as-judge evaluation run targeting an emergent FailureMode or overall coaching quality."""

    __tablename__ = "llm_judge_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("review_sessions.id", ondelete="CASCADE"), index=True)
    benchmark_id: Mapped[int] = mapped_column(ForeignKey("benchmarks.id", ondelete="CASCADE"), index=True)
    failure_mode_id: Mapped[int | None] = mapped_column(
        ForeignKey("failure_modes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(200), default="Binary LLM Judge")
    judge_provider: Mapped[str] = mapped_column(String(64), nullable=False)
    judge_model_id: Mapped[str] = mapped_column(String(160), nullable=False)
    prompt_template: Mapped[str] = mapped_column(Text, default="")
    few_shot_count: Mapped[int] = mapped_column(Integer, default=4)
    target_splits_json: Mapped[str] = mapped_column(Text, default='["train","dev","test"]')
    status: Mapped[str] = mapped_column(String(32), default="completed")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    verdicts: Mapped[list["LLMJudgeVerdict"]] = relationship(
        back_populates="judge_run", cascade="all, delete-orphan"
    )


class LLMJudgeVerdict(Base):
    """Persisted binary pass/fail verdict from an LLM-as-judge run for a single trace."""

    __tablename__ = "llm_judge_verdicts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    judge_run_id: Mapped[int] = mapped_column(ForeignKey("llm_judge_runs.id", ondelete="CASCADE"), index=True)
    review_id: Mapped[int] = mapped_column(ForeignKey("response_reviews.id", ondelete="CASCADE"), index=True)
    response_id: Mapped[int] = mapped_column(ForeignKey("llm_responses.id", ondelete="CASCADE"), index=True)
    verdict: Mapped[str | None] = mapped_column(String(16), nullable=True)  # 'pass' | 'fail' | None
    reasoning: Mapped[str] = mapped_column(Text, default="")
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    tokens_per_sec: Mapped[float] = mapped_column(Float, default=0.0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    judge_run: Mapped["LLMJudgeRun"] = relationship(back_populates="verdicts")
    review: Mapped["ResponseReview"] = relationship()
    response: Mapped["LLMResponse"] = relationship()
