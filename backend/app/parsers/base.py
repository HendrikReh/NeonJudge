"""Canonical data structures returned by all backgammon match parsers."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..engine.analysis import CandidateMoveData  # re-exported: parsers build candidates through engine.analysis
from ..engine.board import BoardState


@dataclass
class ImportedPosition:
    game_num: int
    move_num: int
    player_name: str
    board: BoardState
    xgid: str
    dice: tuple[int, int]
    match_length: int
    away_player: int
    away_opp: int
    crawford: bool
    cube_value: int
    cube_owner: int  # 0=centered, 1=player on roll, -1=opponent
    recorded_move: str
    best_move: str | None = None
    equity_loss: float | None = None
    legal_move_count: int = 1
    analysis_source: str = "none"  # 'xg' | 'gnubg' | 'bgblitz' | 'none'
    candidates: list[CandidateMoveData] = field(default_factory=list)


@dataclass
class ImportedMatch:
    filename: str
    format: str
    player_a: str
    player_b: str
    match_length: int
    positions: list[ImportedPosition] = field(default_factory=list)
    raw_metadata: dict = field(default_factory=dict)
