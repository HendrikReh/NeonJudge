"""eXtreme Gammon (.xg) binary match/session parser with embedded XG analysis extraction."""

from __future__ import annotations

import json
import struct
import zlib
from typing import List, Optional, Tuple

from ..engine.board import BoardState
from ..engine.moves import MoveStep, apply_move_notation, format_steps_notation, generate_legal_moves
from ..engine.xgid import decode_xgid, encode_xgid
from .base import CandidateMoveData, ImportedMatch, ImportedPosition

# XG SaveRecord entry types (standard eXtreme Gammon binary format)
XG_HEADER_MATCH = 0
XG_HEADER_GAME = 1
XG_CUBE = 2
XG_MOVE = 3
XG_FOOTER_GAME = 4
XG_FOOTER_MATCH = 5
XG_RECORD_SIZE = 2560


def _normalize_zero(val: float) -> float:
    return 0.0 if val == 0 else val


def _decode_xg_move_array(raw_moves: Tuple[int, ...], board: BoardState) -> Tuple[str, BoardState, List[MoveStep]]:
    """Decode XG's 8-int move array (4 pairs of from/to; -1 terminates, 25=bar, 0=off)."""
    curr = board.clone()
    steps: List[MoveStep] = []
    for i in range(0, 8, 2):
        f_pt = raw_moves[i]
        t_pt = raw_moves[i + 1]
        if f_pt < 0 or f_pt > 25:
            break
        if curr.points[f_pt] <= 0:
            continue
        hit = False
        curr.points[f_pt] -= 1
        if 1 <= t_pt <= 24:
            if curr.points[t_pt] == -1:
                curr.points[t_pt] = 0
                curr.points[0] -= 1
                hit = True
            curr.points[t_pt] += 1
        steps.append(MoveStep(from_pt=f_pt, to_pt=max(0, t_pt), hit=hit))
    return format_steps_notation(steps), curr, steps


def _parse_xg_save_records(stream: bytes, filename: str) -> ImportedMatch:
    """Parse uncompressed XG 2560-byte SaveRecord chunks."""
    player_a = "Player 1"
    player_b = "Player 2"
    match_length = 0
    game_num = 0
    move_num = 0
    score_a = 0
    score_b = 0
    crawford = False
    cube_value = 1
    cube_owner = 0
    positions: List[ImportedPosition] = []

    offset = 0
    total = len(stream)
    while offset + 64 <= total:
        rec = stream[offset : offset + XG_RECORD_SIZE]
        if len(rec) < 64:
            break
        entry_type = rec[8]

        if entry_type == XG_HEADER_MATCH:
            # Pascal/UTF-8 player strings & match length in header record
            try:
                p1_len = rec[9]
                p2_len = rec[50]
                if 0 < p1_len <= 40:
                    player_a = rec[10 : 10 + p1_len].decode("latin1", errors="ignore").strip() or player_a
                if 0 < p2_len <= 40:
                    player_b = rec[51 : 51 + p2_len].decode("latin1", errors="ignore").strip() or player_b
                ml = struct.unpack_from("<i", rec, 92)[0]
                if 0 <= ml <= 100:
                    match_length = ml
            except Exception:
                pass

        elif entry_type == XG_HEADER_GAME:
            game_num += 1
            move_num = 0
            cube_value = 1
            cube_owner = 0
            try:
                score_a, score_b = struct.unpack_from("<ii", rec, 12)
                crawford = bool(rec[20])
            except Exception:
                pass

        elif entry_type == XG_CUBE:
            try:
                double_flag = struct.unpack_from("<i", rec, 44)[0]
                take_flag = struct.unpack_from("<i", rec, 48)[0]
                if double_flag == 1 and take_flag == 1:
                    cube_value *= 2
            except Exception:
                pass

        elif entry_type == XG_MOVE:
            try:
                # Standard XG MoveRecord layout:
                # PositionI: 26 signed bytes at offset 12..38
                # ActiveP: int32 at offset 64 (1 = player_a, -1 = player_b)
                # Moves: 8 int32 at offset 68..100
                # Dice: 2 int32 at offset 100..108
                raw_pts = list(struct.unpack_from("<26b", rec, 12))
                active_p = struct.unpack_from("<i", rec, 64)[0]
                raw_moves = struct.unpack_from("<8i", rec, 68)
                d1, d2 = struct.unpack_from("<2i", rec, 100)
                if 1 <= d1 <= 6 and 1 <= d2 <= 6:
                    move_num += 1
                    board = BoardState(raw_pts)
                    dice = (d1, d2)
                    move_str, after_board, steps = _decode_xg_move_array(raw_moves, board)
                    legal = generate_legal_moves(board, dice)

                    p_score = score_a if active_p >= 0 else score_b
                    o_score = score_b if active_p >= 0 else score_a
                    away_p = max(0, match_length - p_score) if match_length > 0 else 0
                    away_o = max(0, match_length - o_score) if match_length > 0 else 0

                    xgid = encode_xgid(
                        board=board,
                        cube_value=cube_value,
                        cube_owner=cube_owner,
                        turn=1,
                        dice=dice,
                        score_player=p_score,
                        score_opp=o_score,
                        crawford=crawford,
                        match_length=match_length,
                    )

                    # Extract embedded XG candidate list if present at offset 160
                    candidates: List[CandidateMoveData] = []
                    num_cands = struct.unpack_from("<i", rec, 160)[0]
                    if 1 <= num_cands <= 12 and 164 + num_cands * 56 <= len(rec):
                        for ci in range(num_cands):
                            base = 164 + ci * 56
                            c_moves = struct.unpack_from("<8i", rec, base)
                            eq, win_p, gam_p, bg_p = struct.unpack_from("<4f", rec, base + 32)
                            c_str, c_after, c_steps = _decode_xg_move_array(c_moves, board)
                            candidates.append(
                                CandidateMoveData(
                                    rank=ci + 1,
                                    move=c_str,
                                    equity=round(float(eq), 3),
                                    win_pct=round(float(win_p) * 100, 1) if win_p <= 1.0 else round(float(win_p), 1),
                                    gammon_pct=round(float(gam_p) * 100, 1) if gam_p <= 1.0 else round(float(gam_p), 1),
                                    bg_pct=round(float(bg_p) * 100, 1) if bg_p <= 1.0 else round(float(bg_p), 1),
                                    resulting_board=c_after.to_dict(),
                                    steps=[s.to_dict() for s in c_steps],
                                )
                            )

                    analysis_source = "xg" if candidates else "none"
                    best_move: Optional[str] = None
                    equity_loss: Optional[float] = None
                    if candidates:
                        candidates.sort(key=lambda c: -(c.equity if c.equity is not None else -999.0))
                        best_eq = candidates[0].equity
                        best_move = candidates[0].move
                        for idx, c in enumerate(candidates, start=1):
                            c.rank = idx
                            if best_eq is not None and c.equity is not None:
                                c.diff = _normalize_zero(round(c.equity - best_eq, 3))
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
                            game_num=max(1, game_num),
                            move_num=move_num,
                            player_name=player_a if active_p >= 0 else player_b,
                            board=board,
                            xgid=xgid,
                            dice=dice,
                            match_length=match_length,
                            away_player=away_p,
                            away_opp=away_o,
                            crawford=crawford,
                            cube_value=cube_value,
                            cube_owner=cube_owner,
                            recorded_move=move_str,
                            best_move=best_move,
                            equity_loss=equity_loss,
                            legal_move_count=len(legal),
                            analysis_source=analysis_source,
                            candidates=candidates,
                        )
                    )
            except Exception:
                pass

        offset += XG_RECORD_SIZE

    return ImportedMatch(
        filename=filename,
        format="xg",
        player_a=player_a,
        player_b=player_b,
        match_length=match_length,
        positions=positions,
        raw_metadata={"parser": "xg_binary_parser", "records_scanned": offset // XG_RECORD_SIZE},
    )


def _parse_xg_json_export(payload: dict, filename: str) -> ImportedMatch:
    """Support JSON-serialized XG analysis exports (e.g. from xgdatatools/XG text export)."""
    player_a = payload.get("player_a", "Player 1")
    player_b = payload.get("player_b", "Player 2")
    match_length = int(payload.get("match_length", 0))
    positions: List[ImportedPosition] = []

    for idx, item in enumerate(payload.get("positions", []), start=1):
        xgid_str = item["xgid"]
        xp = decode_xgid(xgid_str)
        board = xp.board.swap_sides() if xp.turn == -1 else xp.board
        cube_owner = -xp.cube_owner if xp.turn == -1 else xp.cube_owner
        score_p = xp.score_opp if xp.turn == -1 else xp.score_player
        score_o = xp.score_player if xp.turn == -1 else xp.score_opp
        dice = tuple(item.get("dice", xp.dice))
        canon_xgid = encode_xgid(
            board=board,
            cube_value=xp.cube_value,
            cube_owner=cube_owner,
            turn=1,
            dice=(int(dice[0]), int(dice[1])),
            score_player=score_p,
            score_opp=score_o,
            crawford=xp.crawford,
            match_length=xp.match_length or match_length,
            max_cube=xp.max_cube,
        )
        recorded = item.get("recorded_move", "Cannot move")
        rec_board, _ = apply_move_notation(board, recorded)
        legal = generate_legal_moves(board, (int(dice[0]), int(dice[1])))

        cands: List[CandidateMoveData] = []
        for ci, c in enumerate(item.get("candidates", []), start=1):
            after_b, steps = apply_move_notation(board, c["move"])
            cands.append(
                CandidateMoveData(
                    rank=ci,
                    move=c["move"],
                    equity=_normalize_zero(round(float(c["equity"]), 3)) if c.get("equity") is not None else None,
                    diff=_normalize_zero(round(float(c["diff"]), 3)) if c.get("diff") is not None else None,
                    win_pct=c.get("win_pct"),
                    gammon_pct=c.get("gammon_pct"),
                    bg_pct=c.get("bg_pct"),
                    resulting_board=after_b.to_dict(),
                    steps=[s.to_dict() for s in steps],
                )
            )

        best_move = cands[0].move if cands else None
        eq_loss = item.get("equity_loss")
        if eq_loss is None and cands:
            matched = next((c for c in cands if c.move == recorded), None)
            if matched is None:
                matched = next(
                    (c for c in cands if c.resulting_board.get("points") == rec_board.points),
                    None,
                )
            if matched and matched.diff is not None:
                eq_loss = _normalize_zero(round(abs(matched.diff), 3))

        eff_ml = xp.match_length or match_length
        away_p = max(0, eff_ml - score_p) if eff_ml > 0 else 0
        away_o = max(0, eff_ml - score_o) if eff_ml > 0 else 0
        positions.append(
            ImportedPosition(
                game_num=int(item.get("game_num", 1)),
                move_num=int(item.get("move_num", idx)),
                player_name=item.get("player_name", player_a),
                board=board,
                xgid=canon_xgid,
                dice=(int(dice[0]), int(dice[1])),
                match_length=eff_ml,
                away_player=away_p,
                away_opp=away_o,
                crawford=xp.crawford,
                cube_value=xp.cube_value,
                cube_owner=cube_owner,
                recorded_move=recorded,
                best_move=best_move,
                equity_loss=eq_loss,
                legal_move_count=len(legal),
                analysis_source="xg" if cands else "none",
                candidates=cands,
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


def parse_xg_bytes(data: bytes, filename: str = "match.xg") -> ImportedMatch:
    """
    Parse an eXtreme Gammon `.xg` file:
    1. Checks for RGMH Rich Game Header + zlib-compressed SaveRecord stream
    2. Checks for raw zlib-compressed or uncompressed SaveRecord stream
    3. Supports JSON-serialized XG export fallback
    """
    stripped = data.lstrip()
    if stripped.startswith(b"{"):
        return _parse_xg_json_export(json.loads(stripped.decode("utf-8")), filename)

    stream = data
    # Rich Game Header starts with b'RGMH'
    if data[:4] == b"RGMH" and len(data) >= 16:
        header_size = struct.unpack_from("<i", data, 8)[0]
        thumb_size = struct.unpack_from("<i", data, 12)[0]
        body_start = header_size if 0 < header_size < len(data) else 16
        if 0 < thumb_size < len(data) - body_start:
            body = data[body_start + thumb_size :]
        else:
            body = data[body_start:]
        # Scan candidate zlib headers (skipping false-positive magic bytes inside thumbnails)
        decompressed: Optional[bytes] = None
        candidates_pos: List[int] = []
        for magic in (b"\x78\x9c", b"\x78\xda", b"\x78\x01"):
            idx = 0
            while True:
                pos = body.find(magic, idx)
                if pos == -1:
                    break
                candidates_pos.append(pos)
                idx = pos + 1
        for pos in sorted(set(candidates_pos)):
            try:
                decompressed = zlib.decompress(body[pos:])
                break
            except zlib.error:
                continue
        stream = decompressed if decompressed is not None else body
    elif data[:2] in (b"\x78\x9c", b"\x78\xda", b"\x78\x01"):
        stream = zlib.decompress(data)

    return _parse_xg_save_records(stream, filename)
