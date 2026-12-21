"""Candidate-move analysis helpers shared by every match parser, the seeders and the gnubg adapter."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from .board import BoardState
from .moves import MoveStep, apply_move_notation, apply_steps


def normalize_zero(val: float) -> float:
    """Turn -0.0 into 0.0 so rounded equities serialize consistently."""
    return 0.0 if val == 0 else val


def away_count(match_length: int, score: int) -> int:
    """Points still needed to win the match (0 for money games)."""
    return max(0, match_length - score) if match_length > 0 else 0


_PCT_KEYS = ("win_pct", "gammon_pct", "bg_pct")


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


def _replay(board: BoardState, c: dict) -> BoardState:
    steps = c.get("steps")
    return apply_steps(board, steps) if steps else apply_move_notation(board, c.get("move") or "")[0]


def _clean_stats(c: dict) -> dict:
    """
    Unreadable engine numbers become None: NaN/Infinity is not valid JSON, and percentages outside
    0-100 come from misread .xg records. One bad percentage discards all three, which are read together.
    """

    def ok(key: str, low: float, high: float) -> bool:
        v = c.get(key)
        return v is None or (isinstance(v, (int, float)) and math.isfinite(v) and low <= round(v, 1) <= high)

    bad = [k for k in ("equity", "diff") if not ok(k, -math.inf, math.inf)]
    if not all(ok(k, 0, 100) for k in _PCT_KEYS):
        bad += _PCT_KEYS
    return {k: None if k in bad else v for k, v in c.items()}


def compact_candidates(board: BoardState, candidates: List[dict]) -> List[dict]:
    """
    Candidate dicts as stored in `positions.candidates_json`. `resulting_board` (a full board dict
    per candidate) is dropped when replaying the candidate's steps on `board` reproduces it, and
    kept as its 26 `after_points` otherwise (e.g. engine data whose steps do not replay exactly).
    Unreadable engine numbers are stored as None.
    """
    out = []
    for c in candidates:
        rb = c.get("resulting_board")
        compact = _clean_stats({k: v for k, v in c.items() if k != "resulting_board"})
        if rb is not None and _replay(board, c).points != list(rb["points"]):
            compact["after_points"] = list(rb["points"])
        out.append(compact)
    return out


def candidates_without_boards(candidates: List[dict]) -> List[dict]:
    """Stored candidates as the API returns them, minus `resulting_board` (cheap: nothing is replayed)."""
    drop = ("resulting_board", "steps", "after_points")
    return [{**{k: v for k, v in c.items() if k not in drop}, "steps": c.get("steps") or []} for c in candidates]


def expand_candidates(board: BoardState, candidates: List[dict]) -> List[dict]:
    """Stored candidates with `resulting_board` rebuilt: from `after_points`, else by replaying the steps."""
    out = []
    for c, expanded in zip(candidates, candidates_without_boards(candidates), strict=True):
        if "after_points" in c:
            after = BoardState(list(c["after_points"]))
        elif c.get("resulting_board") and not c.get("steps"):
            after = BoardState.from_dict(c["resulting_board"])
        else:
            after = _replay(board, c)
        steps = expanded.pop("steps")
        out.append({**expanded, "resulting_board": after.to_dict(), "steps": steps})
    return out


def make_candidate(
    rank: int,
    move: str,
    after_board: BoardState,
    steps: Sequence[MoveStep],
    **stats: Optional[float],
) -> CandidateMoveData:
    """Candidate for an already-resolved move. `stats`: equity, diff, win_pct, gammon_pct, bg_pct."""
    return CandidateMoveData(
        rank=rank,
        move=move,
        resulting_board=after_board.to_dict(),
        steps=[s.to_dict() for s in steps],
        **stats,
    )


def candidate_from_notation(board: BoardState, rank: int, move: str, **stats: Optional[float]) -> CandidateMoveData:
    """Candidate for a move given as notation, resolved against `board`."""
    after_board, steps = apply_move_notation(board, move)
    return make_candidate(rank, move, after_board, steps, **stats)


def rank_candidates(candidates: List[CandidateMoveData]) -> None:
    """Sort by equity (best first, unknown last), renumber ranks and set each diff to the best equity."""
    candidates.sort(key=lambda c: -(c.equity if c.equity is not None else -999.0))
    if not candidates:
        return
    best_eq = candidates[0].equity
    for idx, c in enumerate(candidates, start=1):
        c.rank = idx
        if best_eq is not None and c.equity is not None:
            c.diff = normalize_zero(round(c.equity - best_eq, 3))


def played_equity_loss(
    candidates: Sequence[CandidateMoveData],
    played_move: str,
    played_board: BoardState,
) -> Optional[float]:
    """Equity lost by the played move: match its notation first, then its resulting board."""
    matched = next((c for c in candidates if c.move == played_move), None)
    if matched is None:
        matched = next(
            (c for c in candidates if (c.resulting_board or {}).get("points") == played_board.points),
            None,
        )
    if matched and matched.diff is not None:
        return normalize_zero(round(abs(matched.diff), 3))
    return None


@dataclass
class AnalysisSummary:
    candidates: List[CandidateMoveData]
    best_move: Optional[str]
    equity_loss: Optional[float]
    analysis_source: str


def summarize_analysis(
    candidates: List[CandidateMoveData],
    source: str,
    played_move: str,
    played_board: BoardState,
    played_steps: Sequence[MoveStep] = (),
    *,
    rerank: bool = True,
    equity_loss: Optional[float] = None,
    fallback_to_played: bool = True,
) -> AnalysisSummary:
    """
    Turn a position's engine candidates into best move, played-move equity loss and source label.
    - rerank: sort by equity and recompute ranks/diffs (off when the source already ranked them)
    - equity_loss: use this value instead of computing it from the candidates
    - fallback_to_played: with no candidates, store the played move as the only candidate
    """
    if not candidates:
        fallback = [make_candidate(1, played_move, played_board, played_steps)] if fallback_to_played else []
        return AnalysisSummary(fallback, None, equity_loss, "none")
    if rerank:
        rank_candidates(candidates)
    if equity_loss is None:
        equity_loss = played_equity_loss(candidates, played_move, played_board)
    return AnalysisSummary(candidates, candidates[0].move, equity_loss, source)
