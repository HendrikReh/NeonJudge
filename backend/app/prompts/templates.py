"""Prompt template builder supporting Position-Only vs Engine-Grounded and Single vs Contrast framing."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

from ..engine.board import BoardState
from .representations import render_board_representation


SYSTEM_PROMPT = (
    "You are a world-class backgammon coach explaining why a specific checkerplay is correct. "
    "Always reference exact point numbers from the player-on-roll's perspective (moving 24 -> 1). "
    "Be concrete about blots, hits, primes, anchors, timing, and match-score / gammon implications. "
    "Never invent checkers on empty points or suggest illegal moves."
)


def format_match_label(match_length: int, away_player: int, away_opp: int, crawford: bool) -> str:
    """Match/score context line shown to models and judges, e.g. `13-pt match | 10-away / 1-away (Crawford)`."""
    if match_length <= 0:
        return "Money game"
    craw_txt = " (Crawford)" if crawford else ""
    return f"{match_length}-pt match | {away_player}-away / {away_opp}-away{craw_txt}"


@dataclass
class RenderedPrompt:
    system_prompt: str
    user_prompt: str
    full_text: str
    image_path: Optional[str] = None


def build_checkerplay_prompt(
    board: BoardState,
    xgid: str,
    dice: Tuple[int, int],
    match_length: int,
    away_player: int,
    away_opp: int,
    crawford: bool,
    cube_value: int,
    cube_owner: int,
    target_move: str,
    contrast_move: Optional[str],
    candidates: List[dict],
    prompt_mode: str = "position_only",
    board_rep: str = "structured_xgid",
    framing_mode: str = "contrast",
    renders_dir: Optional[Path] = None,
) -> RenderedPrompt:
    match_label = format_match_label(match_length, away_player, away_opp, crawford)

    cube_owner_txt = "Centered" if cube_owner == 0 else ("Owned by You" if cube_owner > 0 else "Owned by Opponent")
    cube_label = f"{cube_value} ({cube_owner_txt})"

    board_text, img_path = render_board_representation(
        board=board,
        xgid=xgid,
        dice=dice,
        match_label=match_label,
        cube_label=cube_label,
        target_move=target_move,
        board_rep=board_rep,
        renders_dir=renders_dir,
    )

    sections = [
        f"Match Context: {match_label}",
        f"Doubling Cube: {cube_label}",
        f"Dice Roll: {dice[0]}-{dice[1]}",
        "",
        board_text,
    ]

    # Strictly append engine data ONLY in engine_grounded mode
    if prompt_mode == "engine_grounded" and candidates:
        engine_lines = ["", "Engine Analysis (Top Candidate Moves):"]
        for c in candidates[:5]:
            eq_str = f"{c['equity']:+.3f}" if c.get("equity") is not None else "N/A"
            diff_str = f" ({c['diff']:+.3f})" if c.get("diff") is not None and c.get("rank", 1) > 1 else " (Best)"
            wgb = ""
            if c.get("win_pct") is not None:
                wgb = f" | Win {c['win_pct']:.1f}%, Gammon {c.get('gammon_pct', 0.0):.1f}%, BG {c.get('bg_pct', 0.0):.1f}%"
            engine_lines.append(f"{c.get('rank', 1)}. {c['move']:16s} Eq: {eq_str}{diff_str}{wgb}")
        sections.extend(engine_lines)

    # Task framing
    sections.append("")
    if framing_mode == "contrast" and contrast_move and contrast_move != target_move:
        sections.append(
            f"Task: Explain clearly why `{target_move}` is the best checkerplay here, "
            f"and specifically why it outperforms `{contrast_move}`. "
            f"Cover board structure, tactical risks/shots, game plan, and match-score / cube implications where relevant."
        )
    else:
        sections.append(
            f"Task: Explain clearly why `{target_move}` is the correct checkerplay here. "
            f"Cover board structure, tactical risks/shots, game plan, main alternatives, and match-score / cube implications where relevant."
        )

    user_prompt = "\n".join(sections)
    full_text = f"SYSTEM:\n{SYSTEM_PROMPT}\n\nUSER:\n{user_prompt}"
    return RenderedPrompt(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        full_text=full_text,
        image_path=img_path,
    )
