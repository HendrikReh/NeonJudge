"""
Experiment matrix orchestrator: models × prompt_modes × board_reps over a benchmark's items.

Runs are created `queued` and processed in the background (NeonJudge-xn1.15):
- per-provider concurrency limits (local oMLX serializes, cloud providers run a few calls at once);
- transient provider errors (429, 5xx, timeouts, connection drops) are retried with backoff;
- progress is the number of stored responses; cancel is a status flag checked between calls;
- resume re-queues a run and skips items that already have a response;
- runs left `running`/`queued` by a server that stopped are marked `interrupted` at startup.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import re
import weakref
from collections import deque
from dataclasses import dataclass
from typing import Awaitable, Callable, Dict, Iterable, List

from sqlalchemy.orm import Session, sessionmaker

from ..config import settings
from ..db.models import BenchmarkItem, ExperimentRun, LLMResponse, PromptTemplate
from ..db.schemas import ExperimentLaunchRequest, ModelSpec
from ..engine.board import BoardState
from ..evals.code_checks import run_code_checks
from ..evals.move_choice import score_move_choice
from ..prompts.templates import (
    CHOOSE_MOVE,
    CHOOSE_MOVE_EXCLUDED_REPS,
    PromptText,
    RenderedPrompt,
    build_checkerplay_prompt,
)
from .base import LLMCallResult
from .mock_provider import call_mock_model
from .registry import call_provider

SessionFactory = Callable[[], Session]

ACTIVE_STATUSES = ("queued", "running")
RESUMABLE_STATUSES = ("cancelled", "interrupted", "failed")

# Concurrency, retries and backoff live in neonjudge.toml ([runner]).
_TRANSIENT_RE = re.compile(r"(?i)\b(429|5\d\d|rate.?limit|overloaded|timed? ?out|timeout|connection|temporarily)\b")

# Semaphores per event loop (an asyncio.Semaphore binds to the loop it is first awaited on).
_semaphores: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, Dict[str, asyncio.Semaphore]]" = (
    weakref.WeakKeyDictionary()
)
# Runs this process is working on; a cancelled run stays here until its in-flight calls return.
_active_runs: set[int] = set()
# Runs cancelled in this process: checked before each provider call without a database round-trip.
_cancelled_runs: set[int] = set()


def _limit(provider: str) -> int:
    cfg = settings.runner
    return cfg.concurrency.get(provider.lower(), cfg.default_concurrency)


def _semaphore(provider: str) -> asyncio.Semaphore:
    per_loop = _semaphores.setdefault(asyncio.get_running_loop(), {})
    key = provider.lower()
    if key not in per_loop:
        per_loop[key] = asyncio.Semaphore(_limit(key))
    return per_loop[key]


async def _invoke_provider(
    model: ModelSpec,
    system_prompt: str,
    user_prompt: str,
    image_path: str | None,
    board: BoardState,
    dice: tuple[int, int],
    target_move: str,
    contrast_move: str | None,
    away_player: int,
    away_opp: int,
    prompt_mode: str,
    board_rep: str,
    framing_mode: str = "contrast",
) -> LLMCallResult:
    prov = model.provider.lower()
    if prov == "mock":
        # The offline simulator scripts its archetypes from the answer key; real providers only see the prompt.
        return await call_mock_model(
            framing_mode=framing_mode,
            model_id=model.model_id,
            board=board,
            dice=dice,
            target_move=target_move,
            contrast_move=contrast_move,
            away_player=away_player,
            away_opp=away_opp,
            prompt_mode=prompt_mode,
            board_rep=board_rep,
        )
    return await call_provider(
        provider=model.provider,
        model_id=model.model_id,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        image_path=image_path,
        temperature=model.temperature,
        max_tokens=model.max_tokens,
        enable_thinking=model.enable_thinking,
        effort=model.effort,
    )


async def call_with_retry(
    provider: str, call: Callable[[], Awaitable[LLMCallResult]], stopped: Callable[[], bool] = lambda: False
) -> LLMCallResult | None:
    """
    Run `call` under the provider's concurrency limit; retry transient failures with exponential backoff.
    `stopped` is checked once a slot is free, so a cancelled job makes no further calls (returns None).
    Shared by experiment runs and LLM-judge runs.
    """
    cfg = settings.runner
    result: LLMCallResult | None = None
    for attempt in range(cfg.max_attempts):
        async with _semaphore(provider):
            if stopped():
                return None
            result = await call()
        if not result.error_message or not _TRANSIENT_RE.search(result.error_message):
            return result
        if attempt < cfg.max_attempts - 1:
            await asyncio.sleep(cfg.backoff_s * (2**attempt))
    assert result is not None
    return result


async def _invoke_with_retry(model: ModelSpec, stopped: Callable[[], bool], **kwargs) -> LLMCallResult | None:
    return await call_with_retry(model.provider, lambda: _invoke_provider(model=model, **kwargs), stopped)


def _model_spec(run: ExperimentRun) -> ModelSpec:
    params = run.params
    return ModelSpec(
        provider=run.model_provider,
        model_id=run.model_id,
        temperature=params.get("temperature", settings.defaults.model.temperature),
        max_tokens=params.get("max_tokens", settings.defaults.model.max_tokens),
        enable_thinking=params.get("enable_thinking"),
        effort=params.get("effort"),
    )


def validate_launch(req: ExperimentLaunchRequest) -> None:
    """Blind move selection must not leak the answer: position-only prompts, no target-drawing board format."""
    if req.framing_mode != CHOOSE_MOVE:
        return
    if set(req.prompt_modes) != {"position_only"}:
        raise ValueError("choose_move runs are position_only: engine analysis would reveal the best play")
    leaking = sorted(set(req.board_reps) & set(CHOOSE_MOVE_EXCLUDED_REPS))
    if leaking:
        raise ValueError(f"choose_move cannot use {', '.join(leaking)}: that board format shows the target play")


def _prompt_snapshots(db: Session, ids: List[int]) -> List[dict | None]:
    """Copies of the chosen prompt versions, stored on each run; [None] = built-in wording."""
    if not ids:
        return [None]
    snapshots = []
    for pid in dict.fromkeys(ids):
        t = db.get(PromptTemplate, pid)
        if t is None:
            raise ValueError(f"prompt template {pid} does not exist")
        snapshots.append(
            {"id": t.id, "name": t.name, "version": t.version, **{f: getattr(t, f) for f in PromptText.field_names()}}
        )
    return snapshots


def run_prompt(run: ExperimentRun) -> PromptText | None:
    snap = run.prompt_snapshot
    return PromptText.from_dict(snap) if snap else None


def create_runs(db: Session, req: ExperimentLaunchRequest) -> List[ExperimentRun]:
    """One `queued` run per (model, prompt_mode, board_rep, prompt version)."""
    validate_launch(req)
    prompts = _prompt_snapshots(db, req.prompt_template_ids)
    runs: List[ExperimentRun] = []
    for model, prompt_mode, board_rep, prompt in itertools.product(
        req.models, req.prompt_modes, req.board_reps, prompts
    ):
        run = ExperimentRun(
            benchmark_id=req.benchmark_id,
            model_provider=model.provider,
            model_id=model.model_id,
            prompt_mode=prompt_mode,
            board_rep=board_rep,
            framing_mode=req.framing_mode or "item_default",
            params_json=json.dumps(
                {
                    "temperature": model.temperature,
                    "max_tokens": model.max_tokens,
                    "enable_thinking": model.enable_thinking,
                    "effort": model.effort,
                    "framing_override": req.framing_mode,
                    "n_samples": req.n_samples,
                    "prompt": prompt,
                }
            ),
            status="queued",
        )
        db.add(run)
        runs.append(run)
    db.commit()
    for run in runs:
        db.refresh(run)
    return runs


def run_samples(run: ExperimentRun) -> int:
    return int(run.params.get("n_samples") or 1)


def _status(session_factory: SessionFactory, run_id: int) -> str:
    with session_factory() as db:
        run = db.get(ExperimentRun, run_id)
        return run.status if run else "deleted"


def _set_status(session_factory: SessionFactory, run_id: int, status: str, only_if: Iterable[str] | None = None) -> None:
    with session_factory() as db:
        run = db.get(ExperimentRun, run_id)
        if run and (only_if is None or run.status in only_if):
            run.status = status
            db.commit()


@dataclass
class _PreparedItem:
    rendered: RenderedPrompt
    board: BoardState
    dice: tuple[int, int]
    candidates: list
    target_move: str
    contrast_move: str | None
    away_player: int
    away_opp: int
    prompt_mode: str
    board_rep: str
    framing: str


def _prepare_item(session_factory: SessionFactory, run_id: int, item_id: int) -> _PreparedItem | None:
    """Load the item and build its prompt (and vision PNG). Sync: runs in a worker thread."""
    with session_factory() as db:
        run = db.get(ExperimentRun, run_id)
        if run is None or run.status != "running":
            return None
        item = db.get(BenchmarkItem, item_id)
        pos = item.position
        board = pos.board_state
        dice = pos.dice_pair or (0, 0)
        candidates = json.loads(pos.candidates_json or "[]")
        target_move = item.resolved_target
        contrast_move = item.contrast_move
        if not contrast_move and len(candidates) >= 2:
            contrast_move = next((c["move"] for c in candidates if c["move"] != target_move), None)
        override = run.params.get("framing_override")
        framing = override or item.framing_mode
        if framing == CHOOSE_MOVE and override != CHOOSE_MOVE:
            framing = "contrast"  # blind move selection is a launch setting, where validate_launch checks it
        rendered = build_checkerplay_prompt(
            board=board,
            xgid=pos.xgid,
            dice=dice,
            match_length=pos.match_length,
            away_player=pos.away_player,
            away_opp=pos.away_opp,
            crawford=pos.crawford,
            cube_value=pos.cube_value,
            cube_owner=pos.cube_owner,
            target_move=target_move,
            contrast_move=contrast_move,
            candidates=candidates,
            prompt_mode=run.prompt_mode,
            board_rep=run.board_rep,
            framing_mode=framing,
            prompt=run_prompt(run),
        )
        return _PreparedItem(
            rendered=rendered,
            board=board,
            dice=dice,
            candidates=candidates,
            target_move=target_move,
            contrast_move=contrast_move,
            away_player=pos.away_player,
            away_opp=pos.away_opp,
            prompt_mode=run.prompt_mode,
            board_rep=run.board_rep,
            framing=framing,
        )


def _store_response(
    session_factory: SessionFactory,
    run_id: int,
    item_id: int,
    sample_index: int,
    prep: _PreparedItem,
    result: LLMCallResult,
) -> None:
    """Code-check and save one response. Sync: runs in a worker thread."""
    move_choice = None
    checked_target: str | None = prep.target_move
    if prep.framing == CHOOSE_MOVE:
        move_choice = score_move_choice(prep.board, prep.dice, prep.candidates, result.response_text)
        checked_target = move_choice["chosen"]  # the explanation is checked against the model's own play
    # Every generated response passes the deterministic code checks before it is saved.
    code_eval = run_code_checks(
        board=prep.board,
        dice=prep.dice,
        target_move=checked_target,
        response_text=result.response_text,
        contrast_move=prep.contrast_move if prep.framing != CHOOSE_MOVE else None,
    )
    with session_factory() as db:
        db.add(
            LLMResponse(
                run_id=run_id,
                benchmark_item_id=item_id,
                sample_index=sample_index,
                rendered_prompt_text=prep.rendered.full_text,
                rendered_image_path=prep.rendered.image_path,
                response_text=result.response_text,
                thinking_trace=result.thinking_trace,
                code_eval_passed=bool(code_eval["passed"]) and not bool(result.error_message),
                code_eval_json=json.dumps(code_eval),
                latency_ms=result.latency_ms,
                tokens_per_sec=result.tokens_per_sec,
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
                thinking_tokens=result.thinking_tokens,
                cost_usd=result.cost_usd,
                error_message=result.error_message,
                move_choice_json=json.dumps(move_choice) if move_choice is not None else None,
            )
        )
        db.commit()


async def _process_item(
    session_factory: SessionFactory, run_id: int, model: ModelSpec, item_id: int, sample_index: int
) -> bool:
    """Generate, code-check and store one response. Returns True if the provider reported an error."""
    # Database work, PNG rendering and code checks run off the event loop so the API stays responsive.
    prep = await asyncio.to_thread(_prepare_item, session_factory, run_id, item_id)
    if prep is None:
        return False
    result = await _invoke_with_retry(
        model,
        lambda: run_id in _cancelled_runs,
        system_prompt=prep.rendered.system_prompt,
        user_prompt=prep.rendered.user_prompt,
        image_path=prep.rendered.image_path,
        board=prep.board,
        dice=prep.dice,
        target_move=prep.target_move,
        contrast_move=prep.contrast_move,
        away_player=prep.away_player,
        away_opp=prep.away_opp,
        prompt_mode=prep.prompt_mode,
        board_rep=prep.board_rep,
        framing_mode=prep.framing,
    )
    if result is None:  # cancelled while waiting for a provider slot
        return False
    await asyncio.to_thread(_store_response, session_factory, run_id, item_id, sample_index, prep, result)
    return bool(result.error_message)


def is_processing(run_id: int) -> bool:
    return run_id in _active_runs


async def process_run(session_factory: SessionFactory, run_id: int) -> str:
    """Fill in every missing response of a run (resumable). Returns the final status."""
    if run_id in _active_runs:
        return _status(session_factory, run_id)
    _active_runs.add(run_id)
    try:
        return await _process_run(session_factory, run_id)
    finally:
        _active_runs.discard(run_id)


async def _process_run(session_factory: SessionFactory, run_id: int) -> str:
    with session_factory() as db:
        run = db.get(ExperimentRun, run_id)
        if run is None or run.status not in ACTIVE_STATUSES:
            return run.status if run else "deleted"
        run.status = "running"
        db.commit()
        model = _model_spec(run)
        n_samples = run_samples(run)
        existing = (
            db.query(LLMResponse.benchmark_item_id, LLMResponse.sample_index, LLMResponse.error_message)
            .filter(LLMResponse.run_id == run_id)
            .all()
        )
        done = {(item_id, sample) for item_id, sample, _ in existing}
        had_error = any(err for _, _, err in existing)
        item_ids = [
            i.id
            for i in db.query(BenchmarkItem)
            .filter(BenchmarkItem.benchmark_id == run.benchmark_id)
            .order_by(BenchmarkItem.id.asc())
        ]
    # Sample-major order: every item gets its first sample before any item gets a second.
    todo = deque((i, s) for s in range(n_samples) for i in item_ids if (i, s) not in done)

    # A few workers per run, so prompts (and vision PNGs) are only built for calls about to be made;
    # the shared per-provider semaphore bounds the total across runs.
    async def worker() -> bool:
        worker_error = False
        while todo:
            item_id, sample_index = todo.popleft()
            if await _process_item(session_factory, run_id, model, item_id, sample_index):
                worker_error = True
        return worker_error

    try:
        errors = await asyncio.gather(*(worker() for _ in range(min(len(todo), _limit(model.provider)))))
    except Exception:
        _set_status(session_factory, run_id, "failed", only_if=("running",))
        raise
    had_error = had_error or any(errors)
    final = "completed_with_errors" if had_error else "completed"
    _set_status(session_factory, run_id, final, only_if=("running",))
    return _status(session_factory, run_id)


async def process_runs(session_factory: SessionFactory, run_ids: List[int]) -> None:
    """Background entry point: runs of one launch execute side by side, limited per provider."""
    await asyncio.gather(*(process_run(session_factory, rid) for rid in run_ids), return_exceptions=True)


def cancel_run(db: Session, run: ExperimentRun) -> None:
    """Stop scheduling new calls for a run; calls already in flight still store their response."""
    if run.status in ACTIVE_STATUSES:
        run.status = "cancelled"
        db.commit()
        _cancelled_runs.add(run.id)


def requeue_run(db: Session, run: ExperimentRun) -> bool:
    """Queue a stopped run again so process_run fills in only its missing items."""
    if run.status not in RESUMABLE_STATUSES or is_processing(run.id):
        return False
    run.status = "queued"
    db.commit()
    _cancelled_runs.discard(run.id)
    return True


def mark_interrupted_runs(db: Session) -> int:
    """At startup, runs still `queued`/`running` belong to a server that stopped: mark them resumable."""
    stale = db.query(ExperimentRun).filter(ExperimentRun.status.in_(ACTIVE_STATUSES)).all()
    for run in stale:
        run.status = "interrupted"
    db.commit()
    return len(stale)


async def execute_experiment_matrix(db: Session, req: ExperimentLaunchRequest) -> List[ExperimentRun]:
    """Create and run the whole matrix inline (seeding, scripts and tests)."""
    runs = create_runs(db, req)
    factory = sessionmaker(bind=db.get_bind(), autoflush=False)
    for run in runs:
        await process_run(factory, run.id)
    for run in runs:
        db.refresh(run)
    return runs
