"""BGBlitz (.bgf) match/game parser supporting XML, zlib-compressed, and text-structured formats."""

from __future__ import annotations

import gzip
import json
import xml.etree.ElementTree as ET
import zlib
from typing import List, Optional

from ..engine.board import BoardState
from ..engine.moves import apply_move_notation, generate_legal_moves
from ..engine.xgid import decode_xgid, encode_xgid
from .base import CandidateMoveData, ImportedMatch, ImportedPosition
from .mat_parser import parse_mat_bytes
from .xg_parser import _parse_xg_json_export


def _normalize_zero(val: float) -> float:
    return 0.0 if val == 0 else val


def _is_bgblitz_smile_binary(data: bytes) -> bool:
    """Detect native BGBlitz Smile binary JSON containers (JSON header line + gzip/zlib Smile payload)."""
    nl = data.find(b"\n")
    if nl <= 0 or nl > 4096:
        return False
    first_line = data[:nl].strip()
    if not (first_line.startswith(b"{") and first_line.endswith(b"}")):
        return False
    rest = data[nl + 1 :]
    if rest[:2] in (b"\x1f\x8b", b"\x78\x9c", b"\x78\xda", b"\x78\x01") or rest[:3] == b":)\n":
        return True
    return False


def _maybe_decompress(data: bytes) -> bytes:
    if data[:2] == b"\x1f\x8b":
        return gzip.decompress(data)
    if data[:2] in (b"\x78\x9c", b"\x78\xda", b"\x78\x01"):
        return zlib.decompress(data)
    return data


def parse_bgf_bytes(data: bytes, filename: str = "match.bgf") -> ImportedMatch:
    """
    Parse BGBlitz `.bgf` files:
    - Automatically decompresses gzip/zlib containers
    - Parses BGBlitz XML match trees (including embedded `<evaluation>` / `<candidate>` elements)
    - Falls back to Jellyfish-style text move replay if the `.bgf` file is plain-text match log
    """
    if _is_bgblitz_smile_binary(data):
        raise ValueError(
            "Native BGBlitz Smile-binary .bgf detected. Export the match from BGBlitz as .mat/.sgf/.xg "
            "(or convert to JSON via bgf2json) for import into NeonJudge."
        )

    raw = _maybe_decompress(data)
    text = raw.decode("utf-8", errors="replace").strip()

    if text.startswith("{"):
        parsed_json = _parse_xg_json_export(json.loads(text), filename)
        parsed_json.format = "bgf"
        parsed_json.raw_metadata["parser"] = "bgf_json_parser"
        for pos in parsed_json.positions:
            if pos.analysis_source == "xg":
                pos.analysis_source = "bgblitz"
        return parsed_json

    if text.startswith("<"):
        root = ET.fromstring(text)
        player_a = root.attrib.get("player1", root.findtext("player1") or "Player 1")
        player_b = root.attrib.get("player2", root.findtext("player2") or "Player 2")
        match_length = int(root.attrib.get("matchLength", root.findtext("matchLength") or "0"))
        positions: List[ImportedPosition] = []

        games = root.findall(".//game") or [root]
        for g_idx, game_el in enumerate(games, start=1):
            score_a = int(game_el.attrib.get("score1", "0"))
            score_b = int(game_el.attrib.get("score2", "0"))
            crawford = game_el.attrib.get("crawford", "false").lower() in ("1", "true", "yes")
            cube_val = int(game_el.attrib.get("cube", "1"))
            board_a = BoardState.opening()
            move_num = 0

            for mv_el in game_el.findall(".//move"):
                move_num += 1
                side = mv_el.attrib.get("player", "1")
                is_p2 = side in ("2", "B", "b", "white", player_b)
                xgid_attr = mv_el.attrib.get("xgid") or mv_el.findtext("xgid")

                if xgid_attr:
                    xp = decode_xgid(xgid_attr)
                    curr_board = xp.board.swap_sides() if xp.turn == -1 else xp.board
                    dice = xp.dice
                    cube_val = xp.cube_value
                    cube_owner = -xp.cube_owner if xp.turn == -1 else xp.cube_owner
                    p_sc = xp.score_opp if xp.turn == -1 else xp.score_player
                    o_sc = xp.score_player if xp.turn == -1 else xp.score_opp
                    eff_ml = xp.match_length or match_length
                    xgid_str = encode_xgid(
                        board=curr_board,
                        cube_value=cube_val,
                        cube_owner=cube_owner,
                        turn=1,
                        dice=dice,
                        score_player=p_sc,
                        score_opp=o_sc,
                        crawford=xp.crawford,
                        match_length=eff_ml,
                        max_cube=xp.max_cube,
                    )
                    away_p = max(0, eff_ml - p_sc) if eff_ml > 0 else 0
                    away_o = max(0, eff_ml - o_sc) if eff_ml > 0 else 0
                else:
                    curr_board = board_a.swap_sides() if is_p2 else board_a.clone()
                    dice_str = mv_el.attrib.get("dice", "00").replace("-", "")
                    dice = (int(dice_str[0]), int(dice_str[1])) if len(dice_str) == 2 and dice_str.isdigit() else (0, 0)
                    cube_owner = 0
                    p_sc = score_b if is_p2 else score_a
                    o_sc = score_a if is_p2 else score_b
                    away_p = max(0, match_length - p_sc) if match_length > 0 else 0
                    away_o = max(0, match_length - o_sc) if match_length > 0 else 0
                    xgid_str = encode_xgid(
                        board=curr_board,
                        cube_value=cube_val,
                        cube_owner=cube_owner,
                        turn=1,
                        dice=dice,
                        score_player=p_sc,
                        score_opp=o_sc,
                        crawford=crawford,
                        match_length=match_length,
                    )

                if dice == (0, 0):
                    continue

                recorded = (mv_el.attrib.get("played") or mv_el.findtext("played") or "Cannot move").strip()
                after_board, steps = apply_move_notation(curr_board, recorded)
                legal = generate_legal_moves(curr_board, dice)

                cands: List[CandidateMoveData] = []
                for ci, cel in enumerate(mv_el.findall(".//candidate"), start=1):
                    c_mv = cel.attrib.get("move", cel.text or "").strip()
                    if not c_mv:
                        continue
                    c_eq = float(cel.attrib["equity"]) if "equity" in cel.attrib else None
                    c_w = float(cel.attrib["win"]) if "win" in cel.attrib else None
                    c_g = float(cel.attrib["gammon"]) if "gammon" in cel.attrib else None
                    c_bg = float(cel.attrib["bg"]) if "bg" in cel.attrib else None
                    c_after, c_steps = apply_move_notation(curr_board, c_mv)
                    cands.append(
                        CandidateMoveData(
                            rank=ci,
                            move=c_mv,
                            equity=round(c_eq, 3) if c_eq is not None else None,
                            win_pct=c_w,
                            gammon_pct=c_g,
                            bg_pct=c_bg,
                            resulting_board=c_after.to_dict(),
                            steps=[s.to_dict() for s in c_steps],
                        )
                    )

                analysis_source = "bgblitz" if cands else "none"
                best_move: Optional[str] = None
                equity_loss: Optional[float] = None
                if cands:
                    cands.sort(key=lambda c: -(c.equity if c.equity is not None else -999.0))
                    best_eq = cands[0].equity
                    best_move = cands[0].move
                    for idx, c in enumerate(cands, start=1):
                        c.rank = idx
                        if best_eq is not None and c.equity is not None:
                            c.diff = _normalize_zero(round(c.equity - best_eq, 3))
                    matched = next((c for c in cands if c.move == recorded), None)
                    if matched is None:
                        matched = next(
                            (c for c in cands if c.resulting_board.get("points") == after_board.points),
                            None,
                        )
                    if matched and matched.diff is not None:
                        equity_loss = _normalize_zero(round(abs(matched.diff), 3))
                else:
                    cands = [
                        CandidateMoveData(
                            rank=1,
                            move=recorded,
                            resulting_board=after_board.to_dict(),
                            steps=[s.to_dict() for s in steps],
                        )
                    ]

                positions.append(
                    ImportedPosition(
                        game_num=g_idx,
                        move_num=move_num,
                        player_name=player_b if is_p2 else player_a,
                        board=curr_board,
                        xgid=xgid_str,
                        dice=dice,
                        match_length=match_length,
                        away_player=away_p,
                        away_opp=away_o,
                        crawford=crawford,
                        cube_value=cube_val,
                        cube_owner=cube_owner,
                        recorded_move=recorded,
                        best_move=best_move,
                        equity_loss=equity_loss,
                        legal_move_count=len(legal),
                        analysis_source=analysis_source,
                        candidates=cands,
                    )
                )
                board_a = after_board.swap_sides() if is_p2 else after_board

        return ImportedMatch(
            filename=filename,
            format="bgf",
            player_a=player_a,
            player_b=player_b,
            match_length=match_length,
            positions=positions,
            raw_metadata={"parser": "bgf_xml_parser", "games": len(games)},
        )

    # Fallback: plain-text match log inside .bgf
    parsed = parse_mat_bytes(raw, filename=filename)
    parsed.format = "bgf"
    parsed.raw_metadata["parser"] = "bgf_text_fallback"
    return parsed
