"""Canonical data structures returned by all backgammon match parsers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from ..engine.board import BoardState
from ..engine.analysis import CandidateMoveData  # re-exported: parsers build candidates through engine.analysis


@dataclass
class ImportedPosition:
    game_num: int
    move_num: int
    player_name: str
    board: BoardState
    xgid: str
    dice: Tuple[int, int]
    match_length: int
    away_player: int
    away_opp: int
    crawford: bool
    cube_value: int
    cube_owner: int  # 0=centered, 1=player on roll, -1=opponent
    recorded_move: str
    best_move: Optional[str] = None
    equity_loss: Optional[float] = None
    legal_move_count: int = 1
    analysis_source: str = "none"  # 'xg' | 'gnubg' | 'bgblitz' | 'none'
    candidates: List[CandidateMoveData] = field(default_factory=list)


@dataclass
class ImportedMatch:
    filename: str
    format: str
    player_a: str
    player_b: str
    match_length: int
    positions: List[ImportedPosition] = field(default_factory=list)
    raw_metadata: dict = field(default_factory=dict)
