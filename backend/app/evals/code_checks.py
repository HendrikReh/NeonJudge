"""
Deterministic Code-Based Evaluators (Hamel Evals FAQ: prefer cheap, deterministic
code assertions for objective domain failures before building LLM judges).
"""

from __future__ import annotations

import re
from typing import List, Tuple

from ..engine.board import BoardState
from ..engine.moves import apply_move_notation, parse_move_notation, validate_move_step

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

    for m in MOVE_TOKEN_RE.finditer(text):
        raw_tok = m.group(1)
        # Skip obvious fractions like "15/36" or "4/36" (denominator > 24)
        parts = raw_tok.split("/")
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            a, b = int(parts[0]), int(parts[1])
            if a > 25 or b > 25:
                continue
            # Also skip probabilities/match ratios like "1/2" or "3/4" if a < b and b <= 6?
            # Wait: player moves 24 -> 1, so from < to is either a fraction (e.g. 2/5) or backwards move.
            # Heuristic: skip explicit probability/fraction contexts like "3/36", "15/36" (handled above).
            if a < b and b in (2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 36):
                continue

        steps = parse_move_notation(raw_tok)
        for from_pt, to_pt in steps:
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
