"""
Deterministic Code-Based Evaluators (Hamel Evals FAQ: prefer cheap, deterministic
code assertions for objective domain failures before building LLM judges).
"""

from __future__ import annotations

import re
from typing import List, Tuple

from ..engine.board import BoardState
from ..engine.moves import apply_move_notation, generate_legal_moves, parse_move_notation, validate_move_step

MOVE_TOKEN_RE = re.compile(
    r"(?i)\b((?:bar|off|\d{1,2})\*?(?:/(?:bar|off|\d{1,2})\*?)+)(?:\((\d)\))?"
)
PIP_CLAIM_RE = re.compile(r"(?i)\b(\d{2,3})\s*pips?\b")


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

    # 3. Target move coverage
    target_parts = [p.strip() for p in target_move.split() if p.strip()]
    norm_text = text.lower().replace("*", "")
    target_ok = bool(target_parts) and all(p.lower().replace("*", "") in norm_text for p in target_parts)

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
    ]

    all_passed = all(c["passed"] for c in checks)
    return {
        "passed": all_passed,
        "failed_count": sum(1 for c in checks if not c["passed"]),
        "checks": checks,
    }
