"""Optional local GNU Backgammon CLI (`gnubg -t`) auto-analyzer adapter."""

from __future__ import annotations

import re
import shutil
import subprocess
from typing import List, Tuple

from ..config import settings
from .board import BoardState
from .moves import apply_move_notation, generate_legal_moves, format_steps_notation


def is_gnubg_available() -> bool:
    return shutil.which(settings.gnubg_bin) is not None


def analyze_position_with_gnubg(
    xgid: str,
    board: BoardState,
    dice: Tuple[int, int],
    ply: int = 2,
    max_candidates: int = 5,
) -> List[dict]:
    """
    Attempt to analyze a position using local `gnubg -t`.
    Returns normalized CandidateMove dicts:
      [{rank, move, equity, diff, win_pct, gammon_pct, bg_pct, resulting_board, steps}]
    Raises RuntimeError if `gnubg` is unavailable or fails.
    """
    if not is_gnubg_available():
        raise RuntimeError(
            "GNU Backgammon CLI (`gnubg`) is not installed on PATH. "
            "Install it (e.g. `brew install gnubg` on macOS) or run in Position-Only mode."
        )

    commands = "\n".join([
        f"set evaluation chequerplay evaluation plies {ply}",
        f"set xgid {xgid}",
        f"hint {max_candidates}",
        "quit",
    ]) + "\n"

    proc = subprocess.run(
        [settings.gnubg_bin, "-t", "-q"],
        input=commands,
        text=True,
        capture_output=True,
        timeout=30,
    )
    if proc.returncode != 0 and not proc.stdout.strip():
        raise RuntimeError(f"gnubg failed: {proc.stderr.strip()}")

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
        r"^\s*(\d+)\.\s+(?:Cubeful|Cubeless)\s+\S+\s+(.+?)\s+Eq\.:\s*([+-]?\d+\.\d+)(?:\s*\(([+-]?\d+\.\d+)\))?"
    )
    prob_re = re.compile(
        r"^\s*(\d+\.\d+)\s+(\d+\.\d+)\s+(\d+\.\d+)\s*-\s*(\d+\.\d+)\s+(\d+\.\d+)\s+(\d+\.\d+)"
    )

    candidates: List[dict] = []
    lines = stdout.splitlines()
    i = 0
    while i < len(lines) and len(candidates) < max_candidates:
        m = move_re.match(lines[i])
        if m:
            rank = int(m.group(1))
            move_str = m.group(2).strip()
            equity = float(m.group(3))
            diff = float(m.group(4)) if m.group(4) else 0.0
            win_pct, gammon_pct, bg_pct = 50.0, 0.0, 0.0
            if i + 1 < len(lines):
                pm = prob_re.match(lines[i + 1])
                if pm:
                    win_pct = round(float(pm.group(1)) * 100, 1)
                    gammon_pct = round(float(pm.group(2)) * 100, 1)
                    bg_pct = round(float(pm.group(3)) * 100, 1)
                    i += 1
            after_board, steps = apply_move_notation(board, move_str)
            candidates.append({
                "rank": rank,
                "move": move_str,
                "equity": round(equity, 3),
                "diff": round(diff, 3),
                "win_pct": win_pct,
                "gammon_pct": gammon_pct,
                "bg_pct": bg_pct,
                "resulting_board": after_board.to_dict(),
                "steps": [s.to_dict() for s in steps],
            })
        i += 1

    # Fallback: if gnubg returned unparseable output, generate legal moves without equities
    if not candidates:
        legal = generate_legal_moves(board, dice)[:max_candidates]
        for idx, (steps, after_board) in enumerate(legal, start=1):
            candidates.append({
                "rank": idx,
                "move": format_steps_notation(steps),
                "equity": None,
                "diff": None,
                "win_pct": None,
                "gammon_pct": None,
                "bg_pct": None,
                "resulting_board": after_board.to_dict(),
                "steps": [s.to_dict() for s in steps],
            })
    return candidates
