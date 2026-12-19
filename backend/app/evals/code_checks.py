"""
Deterministic Code-Based Evaluators (Hamel Evals FAQ: prefer cheap, deterministic
code assertions for objective domain failures before building LLM judges).
"""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

from ..engine.board import BoardState
from ..engine.moves import apply_move_notation, generate_legal_moves, parse_move_notation, validate_move_step

MOVE_TOKEN_RE = re.compile(
    r"(?i)\b((?:bar|off|\d{1,2})\*?(?:/(?:bar|off|\d{1,2})\*?)+)(?:\((\d)\))?"
)
PIP_CLAIM_RE = re.compile(r"(?i)\b(\d{2,3})\s*pips?\b")

# Pip-race direction claims (used by CODE_PIP_DIRECTION_OK to catch PIP_RACE_FLIP errors)
PIP_BEHIND_PATTERNS = [
    re.compile(r"(?i)\b\d{1,3}[\s-]+pips?\s+(?:behind|down|trailing)\b"),
    re.compile(r"(?i)\b(?:behind|trailing|down)\s+(?:by\s+)?\d{1,3}[\s-]+pips?\b"),
    re.compile(r"(?i)\b(?:a\s+)?\d{1,3}[\s-]+pip\s+(?:deficit|underdog)\b"),
    re.compile(r"(?i)\b(?:you(?:'re|\s+are)\s+(?:currently\s+|already\s+|slightly\s+|well\s+)?(?:behind|trailing)\s+in\s+the\s+race)\b"),
]
PIP_AHEAD_PATTERNS = [
    re.compile(r"(?i)\b\d{1,3}[\s-]+pips?\s+(?:ahead|up|leading)\b"),
    re.compile(r"(?i)\b(?:ahead|leading|up)\s+(?:by\s+)?\d{1,3}[\s-]+pips?\b"),
    re.compile(r"(?i)\b(?:a\s+)?\d{1,3}[\s-]+pip\s+(?:lead|advantage)\b"),
    re.compile(r"(?i)\b(?:you(?:'re|\s+are)\s+(?:currently\s+|already\s+|slightly\s+|well\s+)?(?:ahead|leading)\s+in\s+the\s+race)\b"),
]
_OPP_SUBJECT_RE = re.compile(r"(?i)\b(?:opponent(?:'s)?|opp(?:'s)?|he|his|him|she|her|villain|they|their|o's)\b")
_YOU_SUBJECT_RE = re.compile(r"(?i)\b(?:you(?:'re)?|your|we(?:'re)?|our|player(?:'s)?|x's)\b")
_CONDITIONAL_GUARD_RE = re.compile(
    r"(?i)\b(?:if\s+you\s+were|would\s+(?:be|put|leave)|not\s+(?:actually\s+)?|no\s+longer|instead\s+of|rather\s+than|avoid\s+falling|without\s+falling)\b"
)


# Text allowed between consecutive move tokens that together spell one play
# (e.g. "16/10 10/6", "16/10, 10/6", "**16/10** and **10/6**").
_TOKEN_GAP_RE = re.compile(r"(?i)^[\s,;&+*_`]*(?:(?:and|then|plus)[\s,;&+*_`]*)?$")
_MAX_PLAY_STEPS = 4


def _resulting_points(board: BoardState, pairs: List[Tuple[int, int]]) -> Optional[Tuple[int, ...]]:
    """
    Resulting board for raw (from, to) steps, or None if any step cannot be played.
    Steps are applied highest origin first, so chained notation resolves in any written order.
    """
    if not pairs or any(t >= f for f, t in pairs):
        return None
    ordered = sorted(pairs, key=lambda p: -p[0])
    after, applied = apply_move_notation(board, " ".join(f"{f}/{t}" for f, t in ordered))
    if len(applied) != len(ordered):
        return None
    return tuple(after.points)


def _mentions_target_play(board: BoardState, target_move: str, text: str) -> bool:
    """
    True if some run of adjacent move tokens in `text` produces the same resulting
    board as `target_move`, so equivalent notations count ("16/6" == "16/10 10/6",
    "13/7(2)" == "13/7 13/7") and substrings never do ("16/11" does not contain "6/1").
    """
    target_points = _resulting_points(board, parse_move_notation(target_move))
    if target_points is None:
        # Unplayable or non-move target (e.g. "Cannot move"): require the literal text.
        literal = target_move.strip().lower().replace("*", "")
        return bool(literal) and re.search(rf"(?<![\w/]){re.escape(literal)}(?![\w/])", text.lower().replace("*", "")) is not None

    tokens = []
    for m in MOVE_TOKEN_RE.finditer(text):
        pairs = parse_move_notation(m.group(0))
        if pairs and all(t < f for f, t in pairs):
            tokens.append((m.start(), m.end(), pairs))

    for i in range(len(tokens)):
        pairs: List[Tuple[int, int]] = []
        for j in range(i, len(tokens)):
            if j > i and not _TOKEN_GAP_RE.match(text[tokens[j - 1][1]:tokens[j][0]]):
                break
            pairs = pairs + tokens[j][2]
            if len(pairs) > _MAX_PLAY_STEPS:
                break
            if _resulting_points(board, pairs) == target_points:
                return True
    return False


def _detect_pip_direction_flips(text: str, board: BoardState, after_board: BoardState) -> List[str]:
    """
    Detect unambiguous pip-race direction flips (PIP_RACE_FLIP).
    In backgammon, LOWER pip count = AHEAD (lead > 0); HIGHER pip count = BEHIND (lead < 0).
    Only flags when the claim contradicts BOTH pre-move and post-move canonical advantage
    so borderline moves that swing the race never trigger false positives.
    """
    pre_lead = board.opp_pips - board.you_pips
    post_lead = after_board.opp_pips - after_board.you_pips

    def _is_player_direct_claim(match_start: int) -> bool:
        clause = re.split(r"[.!?\n;:]", text[:match_start])[-1][-80:]
        if _CONDITIONAL_GUARD_RE.search(clause):
            return False
        opp_matches = list(_OPP_SUBJECT_RE.finditer(clause))
        if opp_matches:
            you_matches = list(_YOU_SUBJECT_RE.finditer(clause))
            if not you_matches or opp_matches[-1].start() > you_matches[-1].start():
                return False
        return True

    flips: List[str] = []
    # Strictly ahead both before and after move -> claiming "behind / deficit" is a flip
    if pre_lead > 0 and post_lead > 0:
        for pat in PIP_BEHIND_PATTERNS:
            for m in pat.finditer(text):
                if _is_player_direct_claim(m.start()):
                    flips.append(
                        f'"{m.group(0).strip()}" (canonical: you are AHEAD {board.you_pips} vs {board.opp_pips})'
                    )
    # Strictly behind both before and after move -> claiming "ahead / lead" is a flip
    if pre_lead < 0 and post_lead < 0:
        for pat in PIP_AHEAD_PATTERNS:
            for m in pat.finditer(text):
                if _is_player_direct_claim(m.start()):
                    flips.append(
                        f'"{m.group(0).strip()}" (canonical: you are BEHIND {board.you_pips} vs {board.opp_pips})'
                    )
    return flips


def run_code_checks(
    board: BoardState,
    dice: Tuple[int, int],
    target_move: str,
    response_text: str,
) -> dict:
    """
    Run deterministic backgammon code-based assertions on an LLM response:
    1. CODE_NO_ILLEGAL_MOVE: No move token in the response violates board occupancy,
       bar entry, opponent-blocked points, bear-off rules, or dice distance.
    2. CODE_NO_GHOST_CHECKER: Specifically flags moving from an empty point.
    3. CODE_TARGET_MENTIONED: Verifies the response actually addresses `target_move`.
    4. CODE_PIP_MATH_OK: Any explicit `NNN pips` claim must match canonical before/after pip counts.
    """
    text = response_text or ""
    is_empty = not text.strip()
    after_board, _ = apply_move_notation(board, target_move)

    if is_empty:
        checks = [
            {
                "id": "CODE_NON_EMPTY",
                "name": "Non-empty visible response",
                "passed": False,
                "details": "Empty response (no visible answer emitted).",
                "offending_tokens": [],
            },
            {
                "id": "CODE_NO_ILLEGAL_MOVE",
                "name": "No illegal/blocked moves mentioned",
                "passed": False,
                "details": "Cannot verify: empty response.",
                "offending_tokens": [],
            },
            {
                "id": "CODE_NO_GHOST_CHECKER",
                "name": "No ghost checkers (moving from empty point)",
                "passed": False,
                "details": "Cannot verify: empty response.",
                "offending_tokens": [],
            },
            {
                "id": "CODE_TARGET_MENTIONED",
                "name": "Addresses the target checkerplay",
                "passed": False,
                "details": f"Did not explicitly reference `{target_move}` (empty response).",
                "offending_tokens": [],
            },
            {
                "id": "CODE_PIP_MATH_OK",
                "name": "Explicit pip counts match canonical board",
                "passed": False,
                "details": "Cannot verify: empty response.",
                "offending_tokens": [],
            },
            {
                "id": "CODE_PIP_DIRECTION_OK",
                "name": "Pip-race lead/deficit direction matches board",
                "passed": False,
                "details": "Cannot verify: empty response.",
                "offending_tokens": [],
            },
        ]
        return {
            "passed": False,
            "failed_count": len(checks),
            "checks": checks,
        }

    illegal_moves: List[dict] = []
    ghost_checkers: List[dict] = []
    legal_step_pairs = {
        (s.from_pt, s.to_pt)
        for move_steps, _ in generate_legal_moves(board, dice)
        for s in move_steps
    }
    valid_die_steps = {dice[0], dice[1]} if (1 <= dice[0] <= 6 and 1 <= dice[1] <= 6) else set()

    for m in MOVE_TOKEN_RE.finditer(text):
        raw_tok = m.group(1)
        # Skip obvious fractions like "15/36" or "4/36" (denominator > 24)
        parts = raw_tok.split("/")
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            a, b = int(parts[0]), int(parts[1])
            if a > 25 or b > 25:
                continue
            # Skip explicit probability/fraction ratios like "1/2", "3/4", "2/5"
            if a < b and b in (2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 36):
                continue

        steps = parse_move_notation(raw_tok)
        # Skip slash-separated point lists in prose (e.g. "4/6/8/11/13", "21/19/17/15", "22/21/20/19")
        # A real chained move strictly descends, has <= 4 hops on doubles (each == d1) or <= 2 hops on non-doubles (matching {d1, d2}).
        if len(parts) >= 3:
            if any(f <= t for f, t in steps):
                continue
            if dice[0] == dice[1] and 1 <= dice[0] <= 6:
                if len(steps) > 4 or any((f - t) != dice[0] and t > 0 for f, t in steps):
                    continue
            elif valid_die_steps:
                dists = [f - t for f, t in steps if t > 0]
                if len(steps) > 2 or any(d not in valid_die_steps for d in dists) or (len(dists) == 2 and dists[0] == dists[1]):
                    continue
            elif len(steps) > 4:
                continue

        for from_pt, to_pt in steps:
            if (from_pt, to_pt) in legal_step_pairs:
                continue
            res = validate_move_step(board, from_pt, to_pt, dice=dice)
            if not res["valid"]:
                # Check if valid on the *after_board* (in case LLM refers to a chained continuation)
                res_after = validate_move_step(after_board, from_pt, to_pt, dice=None)
                if res_after["valid"]:
                    continue
                entry = {"token": raw_tok, "from": from_pt, "to": to_pt, "reason": res["reason"]}
                if "No checker" in res["reason"]:
                    ghost_checkers.append(entry)
                else:
                    illegal_moves.append(entry)

    # 3. Target move coverage (board-equivalent notation, not substring match)
    target_ok = _mentions_target_play(board, target_move, text)

    # 4. Explicit pip count consistency
    valid_pips = {
        board.you_pips,
        board.opp_pips,
        after_board.you_pips,
        after_board.opp_pips,
        abs(board.pip_diff),
        abs(after_board.pip_diff),
    }
    bad_pips: List[int] = []
    for pm in PIP_CLAIM_RE.finditer(text):
        claimed = int(pm.group(1))
        if claimed >= 20 and claimed not in valid_pips:
            bad_pips.append(claimed)

    # 5. Pip-race lead/deficit direction (catches PIP_RACE_FLIP: lower pips = ahead)
    pip_flips = _detect_pip_direction_flips(text, board, after_board)

    checks = [
        {
            "id": "CODE_NON_EMPTY",
            "name": "Non-empty visible response",
            "passed": True,
            "details": "Response contains visible explanation text.",
            "offending_tokens": [],
        },
        {
            "id": "CODE_NO_ILLEGAL_MOVE",
            "name": "No illegal/blocked moves mentioned",
            "passed": len(illegal_moves) == 0,
            "details": (
                "All mentioned moves are legal."
                if not illegal_moves
                else "; ".join(f"{e['token']} ({e['reason']})" for e in illegal_moves[:3])
            ),
            "offending_tokens": illegal_moves,
        },
        {
            "id": "CODE_NO_GHOST_CHECKER",
            "name": "No ghost checkers (moving from empty point)",
            "passed": len(ghost_checkers) == 0,
            "details": (
                "No empty-point moves detected."
                if not ghost_checkers
                else "; ".join(f"{e['token']} ({e['reason']})" for e in ghost_checkers[:3])
            ),
            "offending_tokens": ghost_checkers,
        },
        {
            "id": "CODE_TARGET_MENTIONED",
            "name": "Addresses the target checkerplay",
            "passed": target_ok,
            "details": (
                f"Mentions target play `{target_move}`."
                if target_ok
                else f"Did not explicitly reference `{target_move}`."
            ),
            "offending_tokens": [],
        },
        {
            "id": "CODE_PIP_MATH_OK",
            "name": "Explicit pip counts match canonical board",
            "passed": len(bad_pips) == 0,
            "details": (
                "All stated pip counts match canonical before/after values."
                if not bad_pips
                else f"Stated pip count(s) {bad_pips} do not match canonical values {sorted(valid_pips)}."
            ),
            "offending_tokens": bad_pips,
        },
        {
            "id": "CODE_PIP_DIRECTION_OK",
            "name": "Pip-race lead/deficit direction matches board",
            "passed": len(pip_flips) == 0,
            "details": (
                "No pip-race lead/deficit inversion detected."
                if not pip_flips
                else "; ".join(pip_flips[:3])
            ),
            "offending_tokens": pip_flips,
        },
    ]

    all_passed = all(c["passed"] for c in checks)
    return {
        "passed": all_passed,
        "failed_count": sum(1 for c in checks if not c["passed"]),
        "checks": checks,
    }
