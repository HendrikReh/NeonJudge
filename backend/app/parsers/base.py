"""Canonical data structures returned by all backgammon match parsers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from ..engine.board import BoardState


@dataclass
class CandidateMoveData:
    rank: int
    move: str
    equity: Optional[float] = None
    diff: Optional[float] = None
    win_pct: Optional[float] = None
    gammon_pct: Optional[float] = None
    bg_pct: Optional[float] = None
    resulting_board: Optional[dict] = None
    steps: List[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "rank": self.rank,
            "move": self.move,
            "equity": self.equity,
            "diff": self.diff,
            "win_pct": self.win_pct,
            "gammon_pct": self.gammon_pct,
            "bg_pct": self.bg_pct,
            "resulting_board": self.resulting_board,
            "steps": self.steps,
        }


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
