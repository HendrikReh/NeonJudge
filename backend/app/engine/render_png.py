"""High-contrast PNG backgammon board renderer for Vision LLM experiments."""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path
from typing import List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

from .board import BoardState
from .moves import MoveStep


def render_board_png(
    board: BoardState,
    output_dir: Path,
    cube_label: str,
    dice: Tuple[int, int] = (0, 0),
    match_label: str = "",
    arrows: Optional[List[MoveStep]] = None,
    home_right: bool = True,
) -> Path:
    """Render a crisp 720x500 PNG backgammon board with optional trajectory arrows."""
    output_dir.mkdir(parents=True, exist_ok=True)
    sig = f"{board.points}:{dice}:{cube_label}:{match_label}:{arrows}:{home_right}"
    fname = f"board_{hashlib.sha256(sig.encode()).hexdigest()[:14]}.png"
    out_path = output_dir / fname
    if out_path.exists():
        return out_path

    W, H = 720, 500
    img = Image.new("RGB", (W, H), "#161b26")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default()

    # Header bar
    draw.rectangle([0, 0, W, 38], fill="#0f172a")
    header = (
        f"You (Blue, 24->1): {board.you_pips} pips  |  "
        f"Opp (Ivory, 1->24): {board.opp_pips} pips  |  "
        f"Roll: {dice[0]}-{dice[1]}  |  Cube: {cube_label}"
    )
    if match_label:
        header += f"  |  {match_label}"
    draw.text((16, 12), header, fill="#e2e8f0", font=font)

    frame_l = 24
    inner_top = 62
    inner_bot = 468
    point_w = 52
    bar_w = 48
    bar_x = frame_l + 6 * point_w
    tri_h = 172

    # Board felt & center bar
    draw.rectangle([frame_l, inner_top, bar_x, inner_bot], fill="#24332b", outline="#475569", width=2)
    draw.rectangle([bar_x + bar_w, inner_top, bar_x + bar_w + 6 * point_w, inner_bot], fill="#24332b", outline="#475569", width=2)
    draw.rectangle([bar_x, inner_top, bar_x + bar_w, inner_bot], fill="#141a24", outline="#475569", width=2)
    draw.text((bar_x + 12, (inner_top + inner_bot) // 2 - 6), "BAR", fill="#94a3b8", font=font)

    def slot_coords(pt: int) -> Tuple[float, float, bool]:
        is_top = pt >= 13
        if home_right:
            col = (pt - 13) if is_top else (12 - pt)
        else:
            col = (24 - pt) if is_top else (pt - 1)
        x = frame_l + col * point_w + (bar_w if col >= 6 else 0)
        return x, x + point_w / 2, is_top

    # Triangles & numbers
    for pt in range(1, 25):
        x, cx, is_top = slot_coords(pt)
        color = "#6b4232" if pt % 2 == 1 else "#c4ae8f"
        if is_top:
            poly = [(x, inner_top), (x + point_w, inner_top), (cx, inner_top + tri_h)]
            draw.polygon(poly, fill=color)
            draw.text((cx - 6, inner_top - 16), str(pt), fill="#cbd5e1", font=font)
        else:
            poly = [(x, inner_bot), (x + point_w, inner_bot), (cx, inner_bot - tri_h)]
            draw.polygon(poly, fill=color)
            draw.text((cx - 6, inner_bot + 6), str(pt), fill="#cbd5e1", font=font)

    # Checkers
    r = 19
    for pt in range(1, 25):
        cnt = board.points[pt]
        if cnt == 0:
            continue
        owner_you = cnt > 0
        n = abs(cnt)
        _, cx, is_top = slot_coords(pt)
        fill = "#1d4ed8" if owner_you else "#f5efe0"
        outline = "#93c5fd" if owner_you else "#9c8b6e"
        max_draw = min(n, 5)
        step = 32 if n >= 5 else 36
        for i in range(max_draw):
            cy = (inner_top + r + 3 + i * step) if is_top else (inner_bot - r - 3 - i * step)
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill, outline=outline, width=2)
            if i == max_draw - 1 and n > 5:
                draw.text((cx - 4, cy - 6), str(n), fill="#ffffff" if owner_you else "#0f172a", font=font)

    # Bar checkers
    if board.opp_bar > 0:
        cx = bar_x + bar_w / 2
        cy = inner_top + 110
        draw.ellipse([cx - 17, cy - 17, cx + 17, cy + 17], fill="#f5efe0", outline="#ef4444", width=3)
        draw.text((cx - 4, cy - 6), str(board.opp_bar), fill="#0f172a", font=font)
    if board.you_bar > 0:
        cx = bar_x + bar_w / 2
        cy = inner_bot - 110
        draw.ellipse([cx - 17, cy - 17, cx + 17, cy + 17], fill="#1d4ed8", outline="#93c5fd", width=3)
        draw.text((cx - 4, cy - 6), str(board.you_bar), fill="#ffffff", font=font)

    # Arrows overlay
    if arrows:
        for idx, step in enumerate(arrows, start=1):
            if step.from_pt == 25:
                x1, y1 = bar_x + bar_w / 2, inner_bot - 110
            else:
                _, x1, t1 = slot_coords(step.from_pt)
                y1 = inner_top + 70 if t1 else inner_bot - 70
            if step.to_pt == 0:
                x2, y2 = W - 12, inner_bot - 60
            else:
                _, x2, t2 = slot_coords(step.to_pt)
                y2 = inner_top + 86 if t2 else inner_bot - 86
            draw.line([x1, y1, x2, y2], fill="#38bdf8", width=4)
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            draw.ellipse([mx - 10, my - 10, mx + 10, my + 10], fill="#0f172a", outline="#38bdf8", width=2)
            draw.text((mx - 3, my - 6), str(idx), fill="#ffffff", font=font)
            if step.hit:
                draw.ellipse([x2 - 9, y2 - 9, x2 + 9, y2 + 9], fill="#dc2626", outline="#fecaca", width=2)
                draw.text((x2 - 3, y2 - 6), "*", fill="#ffffff", font=font)

    # Runs render side by side: write elsewhere, then rename, so no reader ever opens a half-written image.
    fd, tmp_name = tempfile.mkstemp(dir=output_dir, prefix=".board_", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as tmp:
            img.save(tmp, format="PNG")
        os.chmod(tmp_name, 0o644)  # mkstemp creates 0600; keep the mode a plain save gives
        os.replace(tmp_name, out_path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise
    return out_path
