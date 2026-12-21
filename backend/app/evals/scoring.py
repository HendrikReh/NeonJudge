"""Scoring of one response before it is saved, shared by experiment runs and external trace import."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

from ..engine.board import BoardState
from ..prompts.templates import CHOOSE_MOVE
from .code_checks import run_code_checks
from .move_choice import score_move_choice


@dataclass(frozen=True)
class ResponseScore:
    code_eval: dict
    move_choice: Optional[dict]  # choose_move responses only


def score_response(
    *,
    board: BoardState,
    dice: Tuple[int, int],
    candidates: List[dict],
    target_move: str,
    contrast_move: Optional[str],
    framing: str,
    text: str,
) -> ResponseScore:
    """Every response passes the deterministic code checks; a blind move choice is also scored by equity loss."""
    if framing != CHOOSE_MOVE:
        return ResponseScore(run_code_checks(board, dice, target_move, text, contrast_move=contrast_move), None)
    choice = score_move_choice(board, dice, candidates, text)
    # The explanation is checked against the model's own play, not the answer it never saw.
    return ResponseScore(run_code_checks(board, dice, choice["chosen"], text, contrast_move=None), choice)
