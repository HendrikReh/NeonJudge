"""API payloads of database rows that more than one router returns."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from ..engine.analysis import candidates_without_boards, expand_candidates
from ..engine.board import BoardState
from .models import Position


def utc_iso(when: datetime | None) -> str | None:
    """
    ISO timestamp with its UTC offset. SQLite drops the timezone of the UTC times the models store, and
    JavaScript reads a timestamp without an offset as local time.
    """
    if when is None:
        return None
    return (when.replace(tzinfo=UTC) if when.tzinfo is None else when.astimezone(UTC)).isoformat()


def top_equity_gap(candidates: list[dict]) -> float | None:
    """Equity between the two best candidates, or None when either is unknown."""
    if len(candidates) < 2 or candidates[0].get("equity") is None or candidates[1].get("equity") is None:
        return None
    return round(abs(float(candidates[0]["equity"]) - float(candidates[1]["equity"])), 3)


def serialize_position(p: Position, *, candidate_boards: bool = True) -> dict:
    """`candidate_boards=False` leaves out each candidate's `resulting_board`, half the payload of a match list."""
    board = json.loads(p.board_json)
    stored = json.loads(p.candidates_json or "[]")
    return {
        "id": p.id,
        "match_id": p.match_id,
        "game_num": p.game_num,
        "move_num": p.move_num,
        "player_name": p.player_name,
        "xgid": p.xgid,
        "board": board,
        "dice": p.dice,
        "match_length": p.match_length,
        "away_player": p.away_player,
        "away_opp": p.away_opp,
        "crawford": p.crawford,
        "cube_value": p.cube_value,
        "cube_owner": p.cube_owner,
        "recorded_move": p.recorded_move,
        "best_move": p.best_move,
        "equity_loss": p.equity_loss,
        "top_equity_gap": top_equity_gap(stored),
        "legal_move_count": p.legal_move_count,
        "candidates": (
            expand_candidates(BoardState.from_dict(board), stored)
            if candidate_boards
            else candidates_without_boards(stored)
        ),
        "analysis_source": p.analysis_source,
    }
