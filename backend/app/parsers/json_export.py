"""JSON analysis exports (e.g. from xgdatatools or bgf2json), shared by the .xg and .bgf parsers."""

from __future__ import annotations

import json
from typing import List

from ..engine.analysis import (
    CandidateMoveData,
    away_count,
    candidate_from_notation,
    normalize_zero,
    summarize_analysis,
)
from ..engine.moves import apply_move_notation, generate_legal_moves
from ..engine.xgid import decode_xgid
from .base import ImportedMatch, ImportedPosition


def load_export_json(text: str) -> dict:
    """Python's JSON reader accepts NaN and Infinity; engine exports that contain them mean "no value"."""
    return json.loads(text, parse_constant=lambda _name: None)


def parse_json_export(payload: dict, filename: str) -> ImportedMatch:
    """Support JSON-serialized XG analysis exports (e.g. from xgdatatools/XG text export)."""
    player_a = payload.get("player_a", "Player 1")
    player_b = payload.get("player_b", "Player 2")
    match_length = int(payload.get("match_length", 0))
    positions: List[ImportedPosition] = []

    for idx, item in enumerate(payload.get("positions", []), start=1):
        xgid_str = item["xgid"]
        xp = decode_xgid(xgid_str)
        board, cube_owner, score_p, score_o = xp.on_roll_view()
        d1, d2 = item.get("dice", xp.dice)
        dice = (int(d1), int(d2))
        eff_ml = xp.match_length or match_length
        canon_xgid = xp.canonical(dice=dice, match_length=eff_ml)
        recorded = item.get("recorded_move", "Cannot move")
        rec_board, _ = apply_move_notation(board, recorded)
        legal = generate_legal_moves(board, dice)

        cands: List[CandidateMoveData] = [
            candidate_from_notation(
                board,
                ci,
                c["move"],
                equity=normalize_zero(round(float(c["equity"]), 3)) if c.get("equity") is not None else None,
                diff=normalize_zero(round(float(c["diff"]), 3)) if c.get("diff") is not None else None,
                win_pct=c.get("win_pct"),
                gammon_pct=c.get("gammon_pct"),
                bg_pct=c.get("bg_pct"),
            )
            for ci, c in enumerate(item.get("candidates", []), start=1)
        ]
        # Export already ranks candidates; keep its order, diffs and any explicit equity_loss.
        summary = summarize_analysis(
            cands,
            "xg",
            recorded,
            rec_board,
            rerank=False,
            equity_loss=item.get("equity_loss"),
            fallback_to_played=False,
        )

        away_p = away_count(eff_ml, score_p)
        away_o = away_count(eff_ml, score_o)
        positions.append(
            ImportedPosition(
                game_num=int(item.get("game_num", 1)),
                move_num=int(item.get("move_num", idx)),
                player_name=item.get("player_name", player_a),
                board=board,
                xgid=canon_xgid,
                dice=dice,
                match_length=eff_ml,
                away_player=away_p,
                away_opp=away_o,
                crawford=xp.crawford,
                cube_value=xp.cube_value,
                cube_owner=cube_owner,
                recorded_move=recorded,
                best_move=summary.best_move,
                equity_loss=summary.equity_loss,
                legal_move_count=len(legal),
                analysis_source=summary.analysis_source,
                candidates=summary.candidates,
            )
        )

    return ImportedMatch(
        filename=filename,
        format="xg",
        player_a=player_a,
        player_b=player_b,
        match_length=match_length,
        positions=positions,
        raw_metadata={"parser": "xg_json_export"},
    )
