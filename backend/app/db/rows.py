"""One constructor per ORM row that several imports and seeders create, so a new column has one place to change."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, List, Optional, Sequence, Tuple

from ..engine.analysis import compact_candidates
from ..engine.board import BoardState
from ..evals.failure_modes import STARTER_MODES
from .models import BenchmarkItem, FailureMode, LLMResponse, Position

if TYPE_CHECKING:  # the runners import this module
    from ..evals.scoring import ResponseScore
    from ..parsers.base import ImportedPosition
    from ..runners.base import LLMCallResult


def position_row(
    match_id: int, *, board: BoardState, dice: Tuple[int, int], candidates: Sequence[dict], **columns: Any
) -> Position:
    """Position from candidate dicts (seed fixtures, bundles). `columns`: the plain Position columns."""
    return Position(
        match_id=match_id,
        board_json=json.dumps(board.to_dict()),
        dice=f"{dice[0]}-{dice[1]}",
        candidates_json=json.dumps(compact_candidates(board, list(candidates))),
        **columns,
    )


def imported_position_row(match_id: int, pos: ImportedPosition) -> Position:
    return position_row(
        match_id,
        board=pos.board,
        dice=pos.dice,
        candidates=[c.to_dict() for c in pos.candidates],
        game_num=pos.game_num,
        move_num=pos.move_num,
        player_name=pos.player_name,
        xgid=pos.xgid,
        match_length=pos.match_length,
        away_player=pos.away_player,
        away_opp=pos.away_opp,
        crawford=pos.crawford,
        cube_value=pos.cube_value,
        cube_owner=pos.cube_owner,
        recorded_move=pos.recorded_move,
        best_move=pos.best_move,
        equity_loss=pos.equity_loss,
        legal_move_count=pos.legal_move_count,
        analysis_source=pos.analysis_source,
    )


def benchmark_item_row(
    benchmark_id: int,
    position: Position,
    *,
    framing_mode: str = "contrast",
    dataset_split: str = "dev",
    target_move: Optional[str] = None,
    contrast_move: Optional[str] = None,
    archetype_tags: Sequence[str] = (),
    gold_checklist: Sequence[dict] = (),
    expert_reference_note: str = "",
) -> BenchmarkItem:
    return BenchmarkItem(
        benchmark_id=benchmark_id,
        position=position,
        framing_mode=framing_mode,
        dataset_split=dataset_split,
        target_move=target_move,
        contrast_move=contrast_move,
        archetype_tags_json=json.dumps(list(archetype_tags)),
        gold_checklist_json=json.dumps(list(gold_checklist)),
        expert_reference_note=expert_reference_note,
    )


def starter_failure_modes(benchmark_id: int) -> List[FailureMode]:
    """The taxonomy a seeded benchmark starts with (editable and expandable in Axial Coding Studio)."""
    return [
        FailureMode(
            benchmark_id=benchmark_id, code=m.code, name=m.name, definition=m.definition, severity=m.severity
        )
        for m in STARTER_MODES
        if m.seeded
    ]


def response_row(
    *,
    run_id: int,
    benchmark_item_id: int,
    sample_index: int,
    prompt_text: str,
    image_path: Optional[str],
    result: LLMCallResult,
    score: ResponseScore,
) -> LLMResponse:
    """A scored response. A provider error never counts as passing the code checks."""
    return LLMResponse(
        run_id=run_id,
        benchmark_item_id=benchmark_item_id,
        sample_index=sample_index,
        rendered_prompt_text=prompt_text,
        rendered_image_path=image_path,
        response_text=result.response_text,
        thinking_trace=result.thinking_trace,
        code_eval_passed=bool(score.code_eval["passed"]) and not result.error_message,
        code_eval_json=json.dumps(score.code_eval),
        latency_ms=result.latency_ms,
        tokens_per_sec=result.tokens_per_sec,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        thinking_tokens=result.thinking_tokens,
        cost_usd=result.cost_usd,
        error_message=result.error_message,
        move_choice_json=json.dumps(score.move_choice) if score.move_choice is not None else None,
    )
