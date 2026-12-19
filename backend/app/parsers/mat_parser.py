"""Jellyfish .mat plain-text match parser with full ply-by-ply board replay."""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

from ..engine.board import BoardState
from ..engine.moves import apply_move_notation, generate_legal_moves
from ..engine.xgid import encode_xgid
from .base import CandidateMoveData, ImportedMatch, ImportedPosition


def _parse_single_turn(turn_text: str) -> Tuple[Optional[Tuple[int, int]], Optional[str], Optional[int]]:
    """
    Parse one player's column in a .mat line.
    Returns (dice, move_str, cube_double_value).
    """
    t = turn_text.strip()
    if not t:
        return None, None, None
    dbl = re.search(r"(?i)Doubles\s*=>\s*(\d+)", t)
    if dbl:
        return None, None, int(dbl.group(1))
    if re.search(r"(?i)\b(Takes|Drops|Wins\s+\d+)\b", t):
        return None, None, None
    m = re.match(r"^([1-6])([1-6]):\s*(.*)$", t)
    if not m:
        return None, None, None
    dice = (int(m.group(1)), int(m.group(2)))
    move_str = m.group(3).strip()
    # Strip trailing comments or "Wins N point"
    move_str = re.sub(r"(?i)\s+Wins\s+\d+.*$", "", move_str).strip()
    return dice, move_str or "Cannot move", None


def parse_mat_bytes(data: bytes, filename: str = "match.mat") -> ImportedMatch:
    text = data.decode("utf-8", errors="replace")
    lines = text.splitlines()

    match_length = 0
    player_a = "Player 1"
    player_b = "Player 2"
    score_a = 0
    score_b = 0
    game_num = 0
    move_num = 0
    cube_value = 1
    cube_owner_side = 0  # 0=centered, 1=player_a, 2=player_b
    crawford_used = False
    current_game_crawford = False

    # Board stored from Player A's perspective (Player A moves 24 -> 1)
    board_a = BoardState.opening()
    positions: List[ImportedPosition] = []

    match_len_re = re.compile(r"(?i)(\d+)\s+point\s+match")
    game_re = re.compile(r"(?i)^Game\s+(\d+)")
    score_re = re.compile(r"^\s*(.+?)\s*:\s*(\d+)\s{2,}(.+?)\s*:\s*(\d+)\s*$")
    ply_re = re.compile(r"^\s*(\d+)\)\s+(.*)$")

    for raw_line in lines:
        line = raw_line.rstrip()
        if not line.strip():
            continue

        ml = match_len_re.search(line)
        if ml and match_length == 0:
            match_length = int(ml.group(1))
            continue

        gm = game_re.match(line.strip())
        if gm:
            if current_game_crawford:
                crawford_used = True
                current_game_crawford = False
            game_num = int(gm.group(1))
            move_num = 0
            cube_value = 1
            cube_owner_side = 0
            board_a = BoardState.opening()
            continue

        sm = score_re.match(line)
        if sm:
            player_a = sm.group(1).strip()
            score_a = int(sm.group(2))
            player_b = sm.group(3).strip()
            score_b = int(sm.group(4))
            continue

        pm = ply_re.match(line)
        if not pm:
            continue

        if game_num == 0:
            game_num = 1

        body = pm.group(2)
        # Split into left column (Player A) and right column (Player B) by 2+ spaces
        # Note: sometimes right column starts with spaces (when Player B won opening roll)
        if re.match(r"^\s{8,}", raw_line[raw_line.find(")") + 1 :]):
            left_col = ""
            right_col = body.strip()
        else:
            cols = re.split(r"\s{2,}", body.strip(), maxsplit=1)
            if len(cols) == 1:
                cols = re.split(
                    r"\s+(?=[1-6]{2}:|(?i:Doubles\s*=>|Takes\b|Drops\b|Wins\s+\d+))",
                    body.strip(),
                    maxsplit=1,
                )
            left_col = cols[0]
            right_col = cols[1] if len(cols) > 1 else ""

        is_crawford = (
            match_length > 0
            and not crawford_used
            and ((match_length - score_a == 1) ^ (match_length - score_b == 1))
        )
        if is_crawford:
            current_game_crawford = True

        # Process Player A (left column)
        if left_col:
            dice, move_str, dbl_val = _parse_single_turn(left_col)
            if dbl_val:
                cube_value = dbl_val
                cube_owner_side = 2  # Opponent owns cube after taking
            elif dice and move_str is not None:
                move_num += 1
                legal = generate_legal_moves(board_a, dice)
                after_a, steps = apply_move_notation(board_a, move_str)
                cube_owner_rel = 0 if cube_owner_side == 0 else (1 if cube_owner_side == 1 else -1)
                xgid = encode_xgid(
                    board=board_a,
                    cube_value=cube_value,
                    cube_owner=cube_owner_rel,
                    turn=1,
                    dice=dice,
                    score_player=score_a,
                    score_opp=score_b,
                    crawford=is_crawford,
                    match_length=match_length,
                )
                away_p = max(0, match_length - score_a) if match_length > 0 else 0
                away_o = max(0, match_length - score_b) if match_length > 0 else 0
                cand = CandidateMoveData(
                    rank=1,
                    move=move_str,
                    resulting_board=after_a.to_dict(),
                    steps=[s.to_dict() for s in steps],
                )
                positions.append(
                    ImportedPosition(
                        game_num=game_num,
                        move_num=move_num,
                        player_name=player_a,
                        board=board_a.clone(),
                        xgid=xgid,
                        dice=dice,
                        match_length=match_length,
                        away_player=away_p,
                        away_opp=away_o,
                        crawford=is_crawford,
                        cube_value=cube_value,
                        cube_owner=cube_owner_rel,
                        recorded_move=move_str,
                        best_move=None,
                        equity_loss=None,
                        legal_move_count=len(legal),
                        analysis_source="none",
                        candidates=[cand],
                    )
                )
                board_a = after_a

        # Process Player B (right column)
        if right_col:
            dice, move_str, dbl_val = _parse_single_turn(right_col)
            if dbl_val:
                cube_value = dbl_val
                cube_owner_side = 1
            elif dice and move_str is not None:
                move_num += 1
                board_b = board_a.swap_sides()
                legal = generate_legal_moves(board_b, dice)
                after_b, steps = apply_move_notation(board_b, move_str)
                cube_owner_rel = 0 if cube_owner_side == 0 else (1 if cube_owner_side == 2 else -1)
                xgid = encode_xgid(
                    board=board_b,
                    cube_value=cube_value,
                    cube_owner=cube_owner_rel,
                    turn=1,
                    dice=dice,
                    score_player=score_b,
                    score_opp=score_a,
                    crawford=is_crawford,
                    match_length=match_length,
                )
                away_p = max(0, match_length - score_b) if match_length > 0 else 0
                away_o = max(0, match_length - score_a) if match_length > 0 else 0
                cand = CandidateMoveData(
                    rank=1,
                    move=move_str,
                    resulting_board=after_b.to_dict(),
                    steps=[s.to_dict() for s in steps],
                )
                positions.append(
                    ImportedPosition(
                        game_num=game_num,
                        move_num=move_num,
                        player_name=player_b,
                        board=board_b.clone(),
                        xgid=xgid,
                        dice=dice,
                        match_length=match_length,
                        away_player=away_p,
                        away_opp=away_o,
                        crawford=is_crawford,
                        cube_value=cube_value,
                        cube_owner=cube_owner_rel,
                        recorded_move=move_str,
                        best_move=None,
                        equity_loss=None,
                        legal_move_count=len(legal),
                        analysis_source="none",
                        candidates=[cand],
                    )
                )
                board_a = after_b.swap_sides()

    return ImportedMatch(
        filename=filename,
        format="mat",
        player_a=player_a,
        player_b=player_b,
        match_length=match_length,
        positions=positions,
        raw_metadata={"parser": "mat_parser", "games": game_num},
    )
