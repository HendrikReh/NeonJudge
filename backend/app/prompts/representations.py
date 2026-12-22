"""Board representation renderers for controlled LLM hallucination experiments."""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Tuple

from ..config import settings
from ..engine.board import BoardState
from ..engine.moves import apply_move_notation
from ..engine.render_png import render_board_png


def format_point_list(board: BoardState) -> str:
    you_pts = [f"{pt}-pt ({board.points[pt]})" for pt in range(24, 0, -1) if board.points[pt] > 0]
    opp_pts = [f"{pt}-pt ({-board.points[pt]})" for pt in range(24, 0, -1) if board.points[pt] < 0]
    return (
        f"- Your Checkers ({board.you_pips} pips, Bar: {board.you_bar}, Off: {board.you_off}): "
        f"{', '.join(you_pts) or 'None'}\n"
        f"- Opponent Checkers ({board.opp_pips} pips, Bar: {board.opp_bar}, Off: {board.opp_off}): "
        f"{', '.join(opp_pts) or 'None'}"
    )


def render_ascii_board(board: BoardState, dice: Tuple[int, int], match_label: str, cube_label: str) -> str:
    """Classic GNUbg-style ASCII diagram oriented to player on roll (X = You moving 24->1, O = Opp)."""
    top_pts = list(range(13, 25))
    bot_pts = list(range(12, 0, -1))

    def cell(pt: int, row: int) -> str:
        v = board.points[pt]
        n = abs(v)
        ch = "X" if v > 0 else "O"
        if n == 0 or row >= n:
            return "  "
        if row == 4 and n > 5:
            return f"{n:2d}"
        return f" {ch}"

    lines = [
        " +13-14-15-16-17-18------19-20-21-22-23-24-+     O: Opponent "
        f"({board.opp_pips} pips, Bar: {board.opp_bar})",
    ]
    for r in range(5):
        left = "".join(cell(p, r) + " " for p in top_pts[:6])
        right = "".join(cell(p, r) + " " for p in top_pts[6:])
        bar_ch = f"O{board.opp_bar}" if (r == 2 and board.opp_bar > 0) else "  "
        extra = ""
        if r == 0:
            extra = f"     {match_label}"
        elif r == 1:
            extra = f"     Cube: {cube_label}"
        elif r == 2:
            extra = f"     On Roll: X (You) — Roll: {dice[0]}-{dice[1]}"
        lines.append(f" |{left}| {bar_ch}|{right}|{extra}")

    lines.append("v|                  |BAR|                  |")

    for r in range(4, -1, -1):
        left = "".join(cell(p, r) + " " for p in bot_pts[:6])
        right = "".join(cell(p, r) + " " for p in bot_pts[6:])
        bar_ch = f"X{board.you_bar}" if (r == 2 and board.you_bar > 0) else "  "
        lines.append(f" |{left}| {bar_ch}|{right}|")

    lines.append(
        " +12-11-10--9--8--7-------6--5--4--3--2--1-+     X: You "
        f"({board.you_pips} pips, Bar: {board.you_bar})"
    )
    return "\n".join(lines)


def render_board_representation(
    board: BoardState,
    xgid: str,
    dice: Tuple[int, int],
    match_label: str,
    cube_label: str,
    target_move: Optional[str],
    board_rep: str = "structured_xgid",
    renders_dir: Optional[Path] = None,
) -> Tuple[str, Optional[str]]:
    """
    Build the board section of the prompt according to `board_rep`:
    - `structured_points`: Explicit point-by-point list + pip counts (no raw XGID string)
    - `structured_xgid`: Explicit point-by-point list + pip counts + reference XGID
    - `ascii_board`: Classic GNUbg ASCII diagram + metadata
    - `before_after_diff`: Explicit Before and After checker states + hit/blot deltas
    - `vision_png`: Renders a PNG board with numbered arrows + concise text metadata
    Returns (text_block, optional_image_path_str).
    `target_move=None` (blind move selection) draws no arrows; `before_after_diff` needs a target.
    """
    xgid_footer = (
        f"Reference XGID: {xgid} "
        "(already decoded above — trust the decoded board state; do not manually re-decode the XGID string)"
    )

    if board_rep == "structured_points":
        return (
            f"Board State (Player on Roll moves 24 -> 1):\n"
            f"{format_point_list(board)}\n"
            f"Pip Difference (You - Opp): {board.pip_diff:+d}",
            None,
        )

    if board_rep == "ascii_board":
        ascii_str = render_ascii_board(board, dice, match_label, cube_label)
        return (
            f"ASCII Board (X = You moving 24 -> 1; O = Opponent moving 1 -> 24):\n"
            f"{ascii_str}\n"
            f"{xgid_footer}",
            None,
        )

    if board_rep == "before_after_diff":
        if target_move is None:
            raise ValueError("before_after_diff shows the target play and cannot be used for blind move selection")
        after_board, steps = apply_move_notation(board, target_move)
        you_blots_after = [pt for pt in range(1, 25) if after_board.points[pt] == 1]
        hits = [s.to_pt for s in steps if s.hit]
        return (
            f"BEFORE {target_move} (You move 24 -> 1):\n"
            f"{format_point_list(board)}\n\n"
            f"AFTER {target_move}:\n"
            f"{format_point_list(after_board)}\n"
            f"- Hits inflicted: {hits if hits else 'None'}\n"
            f"- Your resulting blots: {[f'{p}-pt' for p in you_blots_after] or 'None'}\n"
            f"- Pip diff after move: {after_board.pip_diff:+d} (You {after_board.you_pips} vs Opp {after_board.opp_pips})\n"
            f"{xgid_footer}",
            None,
        )

    if board_rep == "vision_png":
        steps = apply_move_notation(board, target_move)[1] if target_move else []
        out_dir = renders_dir or settings.renders_dir
        png_path = render_board_png(
            board=board,
            output_dir=out_dir,
            cube_label=cube_label,
            dice=dice,
            match_label=match_label,
            arrows=steps,
        )
        arrows_txt = f", and blue arrows showing {target_move}" if target_move else ""
        return (
            f"A rendered image of the board (with Blue = You moving 24 -> 1, Ivory = Opponent{arrows_txt}) is attached.\n"
            f"Pip Count (Before): You {board.you_pips} vs Opponent {board.opp_pips} (Diff: {board.pip_diff:+d}).\n"
            f"{xgid_footer}",
            str(png_path),
        )

    # Default: structured_xgid
    return (
        f"Board State (Player on Roll moves 24 -> 1):\n"
        f"{format_point_list(board)}\n"
        f"Pip Difference (You - Opp): {board.pip_diff:+d}\n"
        f"{xgid_footer}",
        None,
    )
