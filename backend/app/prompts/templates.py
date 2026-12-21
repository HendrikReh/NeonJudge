"""Prompt template builder supporting Position-Only vs Engine-Grounded and Single vs Contrast framing."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

from ..engine.board import BoardState
from .representations import render_board_representation

SYSTEM_PROMPT = (
    "You are a world-class backgammon coach explaining why a specific checkerplay is correct. "
    "Always reference exact point numbers from the player-on-roll's perspective (moving 24 -> 1). "
    "Be concrete about blots, hits, primes, anchors, timing, and match-score / gammon implications. "
    "Never invent checkers on empty points or suggest illegal moves."
)

CHOOSE_MOVE_SYSTEM_PROMPT = (
    "You are a world-class backgammon player. Find the best checkerplay for the roll shown and explain your choice. "
    "Always reference exact point numbers from the player-on-roll's perspective (moving 24 -> 1). "
    "Be concrete about blots, hits, primes, anchors, timing, and match-score / gammon implications. "
    "Only choose a legal play that uses the whole roll where possible."
)

CHOOSE_MOVE = "choose_move"
# Board formats that show the target play cannot be used when the model must find it.
CHOOSE_MOVE_EXCLUDED_REPS = ("before_after_diff",)


def check_choose_move(prompt_modes: Iterable[str], board_reps: Iterable[str]) -> None:
    """Raise ValueError when a blind move-selection run would show the answer (launches and trace imports)."""
    if set(prompt_modes) != {"position_only"}:
        raise ValueError("choose_move runs are position_only: engine analysis would reveal the best play")
    leaking = sorted(set(board_reps) & set(CHOOSE_MOVE_EXCLUDED_REPS))
    if leaking:
        raise ValueError(f"choose_move cannot use {', '.join(leaking)}: that board format shows the target play")


# Board formats a run can use, with the label the Experiment Runner shows (served by GET /api/meta).
BOARD_REPS = {
    "structured_points": "Structured Point List (No Raw XGID)",
    "structured_xgid": "Structured Point List + XGID",
    "ascii_board": "GNUbg ASCII Board",
    "before_after_diff": "Before + After Diff",
    "vision_png": "Rendered Board PNG (Vision)",
}


_TASK_SINGLE = (
    "Task: Explain clearly why `{target_move}` is the correct checkerplay here. "
    "Cover board structure, tactical risks/shots, game plan, main alternatives, and match-score / cube implications where relevant."
)
_TASK_CONTRAST = (
    "Task: Explain clearly why `{target_move}` is the best checkerplay here, "
    "and specifically why it outperforms `{contrast_move}`. "
    "Cover board structure, tactical risks/shots, game plan, and match-score / cube implications where relevant."
)
_TASK_CHOOSE = (
    "Task: Find the best checkerplay for this roll. Start your answer with exactly one line "
    "`MOVE: <your move>` in standard notation (e.g. `MOVE: 13/8 6/5*`, `MOVE: bar/22 13/11`), "
    "then explain why it is best: board structure, tactical risks/shots, game plan, the main "
    "alternatives you rejected, and match-score / cube implications where relevant."
)


@dataclass(frozen=True)
class PromptText:
    """
    The user-editable wording of a checkerplay prompt. Everything else in the prompt (match context,
    board, engine analysis) is assembled by code, so prompt-mode isolation does not depend on this text.
    """

    system_prompt: str = SYSTEM_PROMPT
    choose_system_prompt: str = CHOOSE_MOVE_SYSTEM_PROMPT
    task_single: str = _TASK_SINGLE
    task_contrast: str = _TASK_CONTRAST
    task_choose: str = _TASK_CHOOSE

    @classmethod
    def field_names(cls) -> List[str]:
        return [f.name for f in fields(cls)]

    @classmethod
    def from_dict(cls, data: dict) -> "PromptText":
        return cls(**{k: data[k] for k in cls.field_names() if data.get(k) is not None})

    def to_dict(self) -> dict:
        return asdict(self)


DEFAULT_PROMPT = PromptText()

_PLACEHOLDER_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
# Placeholders each field may use, and those it must use.
_ALLOWED = {
    "system_prompt": set(),
    "choose_system_prompt": set(),
    "task_single": {"target_move"},
    "task_contrast": {"target_move", "contrast_move"},
    # Blind move selection must never see the answer: no target or contrast play in its wording.
    "task_choose": set(),
}
_REQUIRED = {"task_single": {"target_move"}, "task_contrast": {"target_move", "contrast_move"}}


def validate_prompt_text(prompt: PromptText) -> List[str]:
    """Problems that would make the prompt unusable or leak the answer; empty when valid."""
    errors = []
    for name in PromptText.field_names():
        value = getattr(prompt, name)
        if not value.strip():
            errors.append(f"{name} is empty")
            continue
        used = set(_PLACEHOLDER_RE.findall(value))
        for bad in sorted(used - _ALLOWED[name]):
            errors.append(f"{name} cannot use {{{bad}}}")
        for missing in sorted(_REQUIRED.get(name, set()) - used):
            errors.append(f"{name} must include {{{missing}}}")
    if "MOVE:" not in prompt.task_choose:
        errors.append("task_choose must ask for a `MOVE:` line: the chosen play is read from it")
    return errors


def _fill(template: str, **values: str) -> str:
    """Substitute known placeholders only, so other braces in user text stay as written."""
    return _PLACEHOLDER_RE.sub(lambda m: values.get(m.group(1), m.group(0)), template)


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
    prompt: Optional[PromptText] = None,
) -> RenderedPrompt:
    prompt = prompt or DEFAULT_PROMPT
    match_label = format_match_label(match_length, away_player, away_opp, crawford)
    choose = framing_mode == CHOOSE_MOVE
    if choose and prompt_mode != "position_only":
        # Engine data would hand the model the answer: blind move selection is position-only by construction.
        raise ValueError("choose_move framing requires prompt_mode 'position_only'")

    cube_owner_txt = "Centered" if cube_owner == 0 else ("Owned by You" if cube_owner > 0 else "Owned by Opponent")
    cube_label = f"{cube_value} ({cube_owner_txt})"

    board_text, img_path = render_board_representation(
        board=board,
        xgid=xgid,
        dice=dice,
        match_label=match_label,
        cube_label=cube_label,
        target_move=None if choose else target_move,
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
                wgb = f" | Win {c['win_pct']:.1f}%, Gammon {c.get('gammon_pct') or 0.0:.1f}%, BG {c.get('bg_pct') or 0.0:.1f}%"
            engine_lines.append(f"{c.get('rank', 1)}. {c['move']:16s} Eq: {eq_str}{diff_str}{wgb}")
        sections.extend(engine_lines)

    # Task framing
    sections.append("")
    if choose:
        sections.append(prompt.task_choose)
    elif framing_mode == "contrast" and contrast_move and contrast_move != target_move:
        sections.append(_fill(prompt.task_contrast, target_move=target_move, contrast_move=contrast_move))
    else:
        sections.append(_fill(prompt.task_single, target_move=target_move))

    system_prompt = prompt.choose_system_prompt if choose else prompt.system_prompt
    user_prompt = "\n".join(sections)
    full_text = f"SYSTEM:\n{system_prompt}\n\nUSER:\n{user_prompt}"
    return RenderedPrompt(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        full_text=full_text,
        image_path=img_path,
    )
