"""Optional local GNU Backgammon CLI (`gnubg -t`) auto-analyzer adapter."""

from __future__ import annotations

import re
import shutil
import subprocess
from typing import List, Optional, Tuple

from ..config import settings
from .analysis import candidate_from_notation, make_candidate, normalize_zero
from .board import BoardState
from .xgid import decode_xgid, encode_xgid


def is_gnubg_available() -> bool:
    return shutil.which(settings.gnubg_bin) is not None


def normalize_xgid_for_gnubg(xgid: str, board: BoardState, dice: Tuple[int, int]) -> str:
    """
    Canonicalize an XGID for `gnubg -t` so GNU Backgammon always evaluates `board`
    from the player-on-roll (`turn=1`) perspective with valid checkerplay dice.
    """
    raw = xgid.strip()
    if not raw:
        return encode_xgid(board, turn=1, dice=dice)

    try:
        xp = decode_xgid(raw)
    except ValueError as exc:
        raise RuntimeError(f"Invalid XGID for gnubg analysis: {xgid!r}") from exc

    effective_dice = dice if (1 <= dice[0] <= 6 and 1 <= dice[1] <= 6) else xp.dice
    cube_owner = xp.cube_owner
    score_player = xp.score_player
    score_opp = xp.score_opp

    # If the incoming XGID encoded the opponent on roll (turn=-1) while `board`
    # has already been flipped to player-on-roll orientation, flip match metadata too.
    if xp.turn == -1 and board.points == xp.board.swap_sides().points and board.points != xp.board.points:
        cube_owner = -cube_owner
        score_player, score_opp = score_opp, score_player

    return encode_xgid(
        board=board,
        cube_value=xp.cube_value,
        cube_owner=cube_owner,
        turn=1,
        dice=effective_dice,
        score_player=score_player,
        score_opp=score_opp,
        crawford=xp.crawford,
        match_length=xp.match_length,
        max_cube=xp.max_cube,
    )


def analyze_position_with_gnubg(
    xgid: str,
    board: BoardState,
    dice: Tuple[int, int],
    ply: Optional[int] = None,
    max_candidates: int = 5,
    timeout: Optional[int] = None,
) -> List[dict]:
    """
    Attempt to analyze a position using local `gnubg -t`.
    Returns normalized CandidateMove dicts:
      [{rank, move, equity, diff, win_pct, gammon_pct, bg_pct, resulting_board, steps}]
    Raises RuntimeError if `gnubg` is unavailable or fails.
    """
    ply = settings.gnubg.ply if ply is None else ply
    timeout = settings.gnubg.timeout_s if timeout is None else timeout
    if not is_gnubg_available():
        raise RuntimeError(
            "GNU Backgammon CLI (`gnubg`) is not installed on PATH. "
            "Install it (e.g. `brew install gnubg` on macOS) or run in Position-Only mode."
        )

    canonical_xgid = normalize_xgid_for_gnubg(xgid, board, dice)

    commands = "\n".join([
        "set output mwc off",
        "set output winpc off",
        "set output digits 3",
        f"set evaluation chequerplay evaluation plies {ply}",
        f"set xgid {canonical_xgid}",
        f"hint {max_candidates}",
        "quit",
    ]) + "\n"

    try:
        proc = subprocess.run(
            [settings.gnubg_bin, "-t", "-q", "-r"],
            input=commands,
            text=True,
            capture_output=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"gnubg timed out after {timeout}s at {ply}-ply") from exc

    stderr_clean = proc.stderr.strip()
    stdout_clean = proc.stdout.strip()
    if proc.returncode != 0:
        detail = stderr_clean or stdout_clean or f"exit code {proc.returncode}"
        raise RuntimeError(f"gnubg failed (exit {proc.returncode}): {detail}")

    combined_lower = f"{stderr_clean}\n{stdout_clean}".lower()
    for err_marker in (
        "not a valid xgid",
        "you must set up a board first",
        "couldn't find a weights file",
    ):
        if err_marker in combined_lower:
            raise RuntimeError(f"gnubg failed: {stderr_clean or stdout_clean}")

    return parse_gnubg_hint_output(proc.stdout, board, dice, max_candidates=max_candidates)


def parse_gnubg_hint_output(
    stdout: str,
    board: BoardState,
    dice: Tuple[int, int],
    max_candidates: int = 5,
) -> List[dict]:
    """Parse `gnubg` hint stdout blocks into normalized CandidateMove dicts."""
    # Example gnubg hint line:
    #  1. Cubeful 2-ply    8/5* 7/5                     Eq.: +0.512
    #     0.624 0.241 0.014 - 0.376 0.095 0.004
    move_re = re.compile(
        r"^\s*(\d+)\.\s+"
        r"(?:(?:Cubeful|Cubeless)\s+\S+|Rollout|Bearoff(?:\s+\S+)?|Database)\s+"
        r"(.+?)\s+Eq\.:\s*([+-]?\d+\.\d+)(?:\s*\(([+-]?\d+\.\d+)\))?"
    )
    prob_re = re.compile(
        r"^\s*(\d+\.\d+)(%?)\s+(\d+\.\d+)%?\s+(\d+\.\d+)%?\s*-\s*(\d+\.\d+)%?\s+(\d+\.\d+)%?\s+(\d+\.\d+)%?"
    )

    candidates: List[dict] = []
    lines = stdout.splitlines()
    i = 0
    while i < len(lines) and len(candidates) < max_candidates:
        m = move_re.match(lines[i])
        if m:
            rank = int(m.group(1))
            move_str = m.group(2).strip()
            equity = normalize_zero(round(float(m.group(3)), 3))
            diff = normalize_zero(round(float(m.group(4)), 3)) if m.group(4) else 0.0
            win_pct, gammon_pct, bg_pct = 50.0, 0.0, 0.0
            if i + 1 < len(lines):
                pm = prob_re.match(lines[i + 1])
                if pm:
                    w_raw = float(pm.group(1))
                    is_pct_sign = bool(pm.group(2))
                    g_raw = float(pm.group(3))
                    bg_raw = float(pm.group(4))
                    opp_w_raw = float(pm.group(5))
                    scale = 1.0 if (is_pct_sign or w_raw > 1.0 or opp_w_raw > 1.0) else 100.0
                    win_pct = normalize_zero(round(w_raw * scale, 1))
                    gammon_pct = normalize_zero(round(g_raw * scale, 1))
                    bg_pct = normalize_zero(round(bg_raw * scale, 1))
                    i += 1
            candidates.append(
                candidate_from_notation(
                    board, rank, move_str,
                    equity=equity, diff=diff, win_pct=win_pct, gammon_pct=gammon_pct, bg_pct=bg_pct,
                ).to_dict()
            )
        i += 1

    # Explicit "no legal moves" (dancing on a closed board)
    if not candidates and "there are no legal moves" in stdout.lower():
        return [make_candidate(1, "Cannot move", board, []).to_dict()]

    # Never substitute unranked legal moves here: callers store the first candidate as gnubg's best move
    if not candidates:
        last_line = next((line.strip() for line in reversed(lines) if line.strip()), "")
        detail = f"last line: {last_line[:200]!r}" if last_line else "the output was empty"
        raise RuntimeError(f"Could not read any moves from gnubg's output for dice {dice[0]}-{dice[1]} ({detail})")
    return candidates
