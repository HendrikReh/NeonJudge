"""GNU Backgammon .sgf match parser supporting embedded move analysis nodes."""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from ..engine.board import BoardState
from ..engine.moves import MoveStep, apply_move_notation, format_steps_notation, generate_legal_moves
from ..engine.xgid import encode_xgid
from .base import CandidateMoveData, ImportedMatch, ImportedPosition


def _normalize_zero(val: float) -> float:
    return 0.0 if val == 0 else val


def _sgf_char_to_point(ch: str, is_white: bool) -> int:
    """
    Convert GNU Backgammon SGF (`GM[6]`) point letter to player-on-roll coordinates (24->1, 25=bar, 0=off).
    In GNUBG SGF:
    - 'a'..'x' map to points 1..24 for White (moving 24->1) and mirrored 24..1 for Black.
    - 'y' = bar (25), 'z' = off (0).
    """
    c = ch.lower()
    if c == "y":
        return 25
    if c == "z":
        return 0
    idx = ord(c) - ord("a") + 1  # 1..24
    if not (1 <= idx <= 24):
        return 0
    return idx if is_white else (25 - idx)


def _decode_sgf_move(code: str, is_white: bool, board: BoardState) -> Tuple[Tuple[int, int], str, BoardState, List[MoveStep]]:
    """Decode GNUBG SGF move value like `32hege` into dice, canonical notation, after-board, and steps."""
    code = code.strip()
    if len(code) < 2 or not code[:2].isdigit():
        return (0, 0), "Cannot move", board.clone(), []
    dice = (int(code[0]), int(code[1]))
    mv_chars = code[2:]
    curr = board.clone()
    steps: List[MoveStep] = []
    for i in range(0, len(mv_chars) - 1, 2):
        f_pt = _sgf_char_to_point(mv_chars[i], is_white)
        t_pt = _sgf_char_to_point(mv_chars[i + 1], is_white)
        if f_pt == 0 or curr.points[f_pt] <= 0:
            continue
        hit = False
        curr.points[f_pt] -= 1
        if t_pt > 0:
            if curr.points[t_pt] == -1:
                curr.points[t_pt] = 0
                curr.points[0] -= 1
                hit = True
            curr.points[t_pt] += 1
        steps.append(MoveStep(from_pt=f_pt, to_pt=t_pt, hit=hit))
    notation = format_steps_notation(steps)
    return dice, notation, curr, steps


def _parse_sgf_nodes(sgf_text: str) -> List[List[Dict[str, List[str]]]]:
    """Bracket- and escape-aware SGF parser splitting games `(;...)` into lists of property dicts."""
    games: List[List[Dict[str, List[str]]]] = []
    n = len(sgf_text)
    i = 0

    while i < n:
        # Advance to start of next top-level game tree '('
        while i < n and sgf_text[i] != "(":
            i += 1
        if i >= n:
            break
        i += 1  # skip '('
        depth = 1
        nodes: List[Dict[str, List[str]]] = []
        current_node: Optional[Dict[str, List[str]]] = None

        while i < n and depth > 0:
            ch = sgf_text[i]
            if ch == "(":
                depth += 1
                i += 1
            elif ch == ")":
                depth -= 1
                i += 1
            elif ch == ";":
                if current_node:
                    nodes.append(current_node)
                current_node = {}
                i += 1
            elif ch.isupper() and current_node is not None:
                key_start = i
                while i < n and sgf_text[i].isupper():
                    i += 1
                key = sgf_text[key_start:i]
                vals: List[str] = []
                while i < n:
                    while i < n and sgf_text[i].isspace():
                        i += 1
                    if i >= n or sgf_text[i] != "[":
                        break
                    i += 1  # skip '['
                    buf: List[str] = []
                    while i < n:
                        c = sgf_text[i]
                        if c == "\\" and i + 1 < n:
                            buf.append(sgf_text[i + 1])
                            i += 2
                        elif c == "]":
                            i += 1
                            break
                        else:
                            buf.append(c)
                            i += 1
                    vals.append("".join(buf))
                if vals:
                    current_node.setdefault(key, []).extend(vals)
            else:
                i += 1

        if current_node:
            nodes.append(current_node)
        if nodes:
            games.append(nodes)

    return games


def _parse_sgf_analysis_candidates(
    a_vals: List[str],
    is_white: bool,
    board: BoardState,
) -> List[CandidateMoveData]:
    """
    Parse GNUBG SGF `A[...]` analysis property values.
    Supports:
    - Real GNUBG SGF format: `A[0][qvsv E ver 3 <w> <wg> <wbg> <lg> <lbg> <eq> ...]`
    - Older GNUBG compact format: `A[qvsv E <w> <wg> <wbg> <lg> <lbg> <eq> ...]` or `A[mv E <eq> <w> <g> <bg>]`
    - Readable pipe notation: `A[8/5* 7/5 | +0.512 | 62.4 24.1 1.4]`
    """
    candidates: List[CandidateMoveData] = []
    for raw in a_vals:
        raw_s = raw.strip()
        if not raw_s:
            continue
        # Leading bracket in real GNUBG SGF `A[0][...]` is the 0-based index of the played move
        if raw_s.isdigit():
            continue

        if "|" in raw_s:
            parts = [p.strip() for p in raw_s.split("|")]
            move_str = parts[0]
            eq = _normalize_zero(round(float(parts[1]), 3)) if len(parts) > 1 and parts[1] else None
            win_p = gam_p = bg_p = None
            if len(parts) > 2:
                nums = re.findall(r"[+-]?\d+(?:\.\d+)?", parts[2])
                if len(nums) >= 3:
                    win_p, gam_p, bg_p = float(nums[0]), float(nums[1]), float(nums[2])
            after_b, steps = apply_move_notation(board, move_str)
            candidates.append(
                CandidateMoveData(
                    rank=len(candidates) + 1,
                    move=move_str,
                    equity=eq,
                    win_pct=win_p,
                    gammon_pct=gam_p,
                    bg_pct=bg_p,
                    resulting_board=after_b.to_dict(),
                    steps=[s.to_dict() for s in steps],
                )
            )
            continue

        # Real GNUBG SGF: `<mv_code> E ver <N> <w> <wg> <wbg> <lg> <lbg> <eq> ...`
        m_ver = re.match(r"^([a-zA-Z]{2,8})\s+E\s+ver\s+\d+\s+(.*)$", raw_s)
        if m_ver:
            mv_code = m_ver.group(1)
            nums = [float(x) for x in re.findall(r"[+-]?\d+\.\d+", m_ver.group(2))]
            if len(nums) >= 6:
                win_p = _normalize_zero(round(nums[0] * 100, 1))
                gam_p = _normalize_zero(round(nums[1] * 100, 1))
                bg_p = _normalize_zero(round(nums[2] * 100, 1))
                eq = _normalize_zero(round(nums[5], 3))
                _, move_str, after_b, steps = _decode_sgf_move("11" + mv_code, is_white, board)
                candidates.append(
                    CandidateMoveData(
                        rank=len(candidates) + 1,
                        move=move_str,
                        equity=eq,
                        win_pct=win_p,
                        gammon_pct=gam_p,
                        bg_pct=bg_p,
                        resulting_board=after_b.to_dict(),
                        steps=[s.to_dict() for s in steps],
                    )
                )
            continue

        # Older GNUBG or compact `A[mv E ...]`
        m = re.match(r"^([a-zA-Z]{2,8})\s+E\s+(.*)$", raw_s)
        if m:
            mv_code = m.group(1)
            nums = [float(x) for x in re.findall(r"[+-]?\d+\.\d+", m.group(2))]
            if len(nums) >= 6:
                win_p = _normalize_zero(round(nums[0] * 100, 1))
                gam_p = _normalize_zero(round(nums[1] * 100, 1))
                bg_p = _normalize_zero(round(nums[2] * 100, 1))
                eq = _normalize_zero(round(nums[5], 3))
            elif len(nums) >= 1:
                eq = _normalize_zero(round(nums[0], 3))
                win_p = _normalize_zero(round(nums[1] * 100, 1)) if len(nums) >= 2 else None
                gam_p = _normalize_zero(round(nums[2] * 100, 1)) if len(nums) >= 3 else None
                bg_p = _normalize_zero(round(nums[3] * 100, 1)) if len(nums) >= 4 else None
            else:
                continue
            _, move_str, after_b, steps = _decode_sgf_move("11" + mv_code, is_white, board)
            candidates.append(
                CandidateMoveData(
                    rank=len(candidates) + 1,
                    move=move_str,
                    equity=eq,
                    win_pct=win_p,
                    gammon_pct=gam_p,
                    bg_pct=bg_p,
                    resulting_board=after_b.to_dict(),
                    steps=[s.to_dict() for s in steps],
                )
            )

    if candidates:
        candidates.sort(key=lambda c: -(c.equity if c.equity is not None else -999.0))
        best_eq = candidates[0].equity
        for idx, c in enumerate(candidates, start=1):
            c.rank = idx
            if best_eq is not None and c.equity is not None:
                c.diff = _normalize_zero(round(c.equity - best_eq, 3))
    return candidates


def parse_sgf_bytes(data: bytes, filename: str = "match.sgf") -> ImportedMatch:
    text = data.decode("utf-8", errors="replace")
    games = _parse_sgf_nodes(text)

    player_a = "Black"
    player_b = "White"
    match_length = 0
    positions: List[ImportedPosition] = []

    for g_idx, nodes in enumerate(games, start=1):
        root = nodes[0]
        if "PB" in root:
            player_a = root["PB"][0]
        if "PW" in root:
            player_b = root["PW"][0]

        score_b_black = 0
        score_w_white = 0
        crawford = False
        for mi in root.get("MI", []):
            if ":" in mi:
                k, v = mi.split(":", 1)
                k = k.strip().lower()
                if k == "length" and v.isdigit():
                    match_length = int(v)
                elif k == "bs" and v.isdigit():
                    score_b_black = int(v)
                elif k == "ws" and v.isdigit():
                    score_w_white = int(v)
                elif k == "crawford":
                    crawford = v.strip().lower() in ("1", "true", "yes")

        board_black = BoardState.opening()
        cube_value = 1
        cube_owner_side = 0  # 0=centered, 1=black, 2=white
        move_num = 0

        for node in nodes[1:]:
            if "B" in node or "W" in node:
                is_white = "W" in node
                val = node["W"][0] if is_white else node["B"][0]
                if val.lower() in ("double", "take", "drop"):
                    if val.lower() == "double":
                        cube_value *= 2
                        cube_owner_side = 1 if is_white else 2
                    continue

                move_num += 1
                curr_board = board_black.swap_sides() if is_white else board_black.clone()
                dice, move_str, after_board, steps = _decode_sgf_move(val, is_white, curr_board)
                if dice == (0, 0):
                    continue

                legal = generate_legal_moves(curr_board, dice)
                p_score = score_w_white if is_white else score_b_black
                o_score = score_b_black if is_white else score_w_white
                away_p = max(0, match_length - p_score) if match_length > 0 else 0
                away_o = max(0, match_length - o_score) if match_length > 0 else 0
                cube_rel = 0 if cube_owner_side == 0 else (1 if (cube_owner_side == 2) == is_white else -1)

                xgid = encode_xgid(
                    board=curr_board,
                    cube_value=cube_value,
                    cube_owner=cube_rel,
                    turn=1,
                    dice=dice,
                    score_player=p_score,
                    score_opp=o_score,
                    crawford=crawford,
                    match_length=match_length,
                )

                candidates = _parse_sgf_analysis_candidates(node.get("A", []), is_white, curr_board)
                analysis_source = "gnubg" if candidates else "none"
                best_move: Optional[str] = None
                equity_loss: Optional[float] = None

                if candidates:
                    best_move = candidates[0].move
                    matched = next((c for c in candidates if c.move == move_str), None)
                    if matched is None:
                        matched = next(
                            (c for c in candidates if c.resulting_board.get("points") == after_board.points),
                            None,
                        )
                    if matched and matched.diff is not None:
                        equity_loss = _normalize_zero(round(abs(matched.diff), 3))
                else:
                    candidates = [
                        CandidateMoveData(
                            rank=1,
                            move=move_str,
                            resulting_board=after_board.to_dict(),
                            steps=[s.to_dict() for s in steps],
                        )
                    ]

                positions.append(
                    ImportedPosition(
                        game_num=g_idx,
                        move_num=move_num,
                        player_name=player_b if is_white else player_a,
                        board=curr_board,
                        xgid=xgid,
                        dice=dice,
                        match_length=match_length,
                        away_player=away_p,
                        away_opp=away_o,
                        crawford=crawford,
                        cube_value=cube_value,
                        cube_owner=cube_rel,
                        recorded_move=move_str,
                        best_move=best_move,
                        equity_loss=equity_loss,
                        legal_move_count=len(legal),
                        analysis_source=analysis_source,
                        candidates=candidates,
                    )
                )

                board_black = after_board.swap_sides() if is_white else after_board

    return ImportedMatch(
        filename=filename,
        format="sgf",
        player_a=player_a,
        player_b=player_b,
        match_length=match_length,
        positions=positions,
        raw_metadata={"parser": "sgf_parser", "games": len(games)},
    )
