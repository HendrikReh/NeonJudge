"""Backgammon legal-move generator, notation parser, applier, and move validator."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from .board import BoardState


@dataclass(frozen=True)
class MoveStep:
    from_pt: int  # 25 = bar, 1..24 = board point
    to_pt: int    # 1..24 = board point, 0 = bear off
    hit: bool = False

    def to_dict(self) -> dict:
        return {"from": self.from_pt, "to": self.to_pt, "hit": self.hit}


def _apply_single_die(board: BoardState, from_pt: int, die: int) -> Optional[Tuple[BoardState, MoveStep]]:
    """Attempt to play one die from `from_pt`. Returns (next_board, step) or None if illegal."""
    if die < 1 or die > 6:
        return None
    if board.you_bar > 0 and from_pt != 25:
        return None
    if from_pt < 1 or from_pt > 25:
        return None
    if board.points[from_pt] <= 0:
        return None

    to_pt = from_pt - die
    if to_pt >= 1:
        # Cannot land on opponent point (>= 2 opponent checkers)
        if board.points[to_pt] <= -2:
            return None
        nxt = board.clone()
        nxt.points[from_pt] -= 1
        hit = False
        if nxt.points[to_pt] == -1:
            nxt.points[to_pt] = 0
            nxt.points[0] -= 1  # Opponent to bar
            hit = True
        nxt.points[to_pt] += 1
        return nxt, MoveStep(from_pt=from_pt, to_pt=to_pt, hit=hit)

    # Bearing off (to_pt <= 0)
    if not board.all_in_home_board():
        return None
    highest = board.highest_player_point()
    if to_pt == 0 or from_pt == highest:
        nxt = board.clone()
        nxt.points[from_pt] -= 1
        return nxt, MoveStep(from_pt=from_pt, to_pt=0, hit=False)
    return None


def generate_legal_moves(board: BoardState, dice: Tuple[int, int]) -> List[Tuple[List[MoveStep], BoardState]]:
    """
    Generate all distinct legal full-turn moves for `dice` on `board`, enforcing:
    - Bar re-entry priority
    - Must play maximum number of dice possible
    - If only 1 die of a non-double can be played, must play the higher die
    """
    d1, d2 = dice
    if d1 < 1 or d1 > 6 or d2 < 1 or d2 > 6:
        return []

    die_sequences = [[d1, d1, d1, d1]] if d1 == d2 else [[d1, d2], [d2, d1]]
    results: List[Tuple[List[MoveStep], BoardState, List[int]]] = []
    # Playing the same checkers in another order reaches the same board with the same dice left, and
    # everything after it is identical: only the first path is followed (and kept by the dedupe below).
    visited: set[Tuple[Tuple[int, ...], Tuple[int, ...]]] = set()

    def dfs(curr: BoardState, remaining: List[int], steps: List[MoveStep], used_dice: List[int]) -> None:
        state = (tuple(curr.points), tuple(remaining))
        if state in visited:
            return
        visited.add(state)
        if not remaining:
            results.append((steps, curr, used_dice))
            return
        die = remaining[0]
        rest = remaining[1:]
        sources = [25] if curr.you_bar > 0 else [pt for pt in range(24, 0, -1) if curr.points[pt] > 0]
        moved = False
        for src in sources:
            applied = _apply_single_die(curr, src, die)
            if applied is not None:
                moved = True
                nxt_board, step = applied
                dfs(nxt_board, rest, steps + [step], used_dice + [die])
        if not moved:
            # Cannot use this die; record partial sequence (and for doubles stop)
            results.append((steps, curr, used_dice))

    for seq in die_sequences:
        dfs(board, seq, [], [])

    if not results:
        return [([], board.clone())]

    max_used = max(len(u) for _, _, u in results)
    filtered = [(st, bd, u) for st, bd, u in results if len(u) == max_used]

    # Non-double rule: if only 1 die playable, must play the higher die
    if d1 != d2 and max_used == 1:
        max_die = max(u[0] for _, _, u in filtered)
        filtered = [(st, bd, u) for st, bd, u in filtered if u[0] == max_die]

    # Deduplicate by resulting board state (canonicalize order of steps)
    unique: Dict[Tuple[int, ...], Tuple[List[MoveStep], BoardState]] = {}
    for st, bd, _ in filtered:
        key = tuple(bd.points)
        if key not in unique:
            unique[key] = (st, bd)
    return list(unique.values())


def format_point(pt: int) -> str:
    if pt == 25:
        return "bar"
    if pt == 0:
        return "off"
    return str(pt)


def format_steps_notation(steps: List[MoveStep]) -> str:
    if not steps:
        return "Cannot move"
    # Sort descending by from_pt then to_pt for clean canonical notation
    ordered = sorted(steps, key=lambda s: (-s.from_pt, -s.to_pt))
    return " ".join(
        f"{format_point(s.from_pt)}/{format_point(s.to_pt)}{'*' if s.hit else ''}"
        for s in ordered
    )


# Move tokens such as bar/22*, 6/2\*, 13/7(2), 24/20*/18, 6/off. Group 1 = chain, group 2 = repeat count.
# Match an optional hit marker (`*` or markdown-escaped `\*`) without consuming closing markdown bold (`**`).
MOVE_TOKEN_RE = re.compile(
    r"(?i)\b((?:bar|off|\d{1,2})(?:\\\*|\*(?!\*(?!\*)))?(?:/(?:bar|off|\d{1,2})(?:\\\*|\*(?!\*(?!\*)))?)+)(?:\((\d)\))?"
)


def _parse_point_token(tok: str) -> Optional[int]:
    t = tok.strip().lower().replace("\\*", "").rstrip("*")
    if t in ("bar", "b", "25"):
        return 25
    if t in ("off", "o", "0"):
        return 0
    if t.isdigit():
        val = int(t)
        if 0 <= val <= 25:
            return val
    return None


def parse_move_notation(notation: str) -> List[Tuple[int, int]]:
    """
    Parse standard backgammon move notation into raw (from_pt, to_pt) step pairs.
    Supports:
    - `8/5* 7/5`
    - `bar/22 13/11`
    - `13/7(2)` or `8/5*(2)`
    - chained moves: `24/20*/18` -> (24, 20), (20, 18)
    - `6/off 4/off`
    """
    cleaned = notation.strip()
    if not cleaned or cleaned.lower() in ("cannot move", "no move", "pass", "dance", "dances"):
        return []

    steps: List[Tuple[int, int]] = []
    for m in MOVE_TOKEN_RE.finditer(cleaned):
        chain_str = m.group(1)
        repeat = int(m.group(2)) if m.group(2) else 1
        parts = chain_str.split("/")
        pts = [_parse_point_token(p) for p in parts]
        if any(p is None for p in pts):
            continue
        for _ in range(repeat):
            for i in range(len(pts) - 1):
                steps.append((pts[i], pts[i + 1]))  # type: ignore[arg-type]
    return steps


def _apply_pair(curr: BoardState, from_pt: int, to_pt: int) -> Optional[MoveStep]:
    """Move one checker in place (hitting a lone opponent blot); None if there is nothing to move."""
    if from_pt < 1 or from_pt > 25 or curr.points[from_pt] <= 0:
        return None
    if to_pt == 0:
        curr.points[from_pt] -= 1
        return MoveStep(from_pt=from_pt, to_pt=0, hit=False)
    if to_pt < 1 or to_pt > 24:
        return None
    hit = False
    curr.points[from_pt] -= 1
    if curr.points[to_pt] == -1:
        curr.points[to_pt] = 0
        curr.points[0] -= 1
        hit = True
    curr.points[to_pt] += 1
    return MoveStep(from_pt=from_pt, to_pt=to_pt, hit=hit)


def apply_move_notation(board: BoardState, notation: str) -> Tuple[BoardState, List[MoveStep]]:
    """
    Apply a move notation string to `board` and return (resulting_board, MoveStep[]).
    Handles both single-die steps and combined multi-die steps (e.g., `13/8` on 3-2).
    """
    curr = board.clone()
    applied = (_apply_pair(curr, f, t) for f, t in parse_move_notation(notation))
    return curr, [s for s in applied if s is not None]


def apply_steps(board: BoardState, steps: List[dict]) -> BoardState:
    """Replay stored step dicts ({"from", "to", ...}) on `board` and return the resulting board."""
    curr = board.clone()
    for st in steps:
        _apply_pair(curr, int(st["from"]), int(st["to"]))
    return curr


def validate_move_step(board: BoardState, from_pt: int, to_pt: int, dice: Optional[Tuple[int, int]] = None) -> dict:
    """
    Validate a single move step mentioned in an LLM explanation for Board-Text Cross-Highlighting.
    Detects ghost checkers, bar-entry violations, blocked destination points, bear-off errors, and dice mismatches.
    """
    if from_pt < 1 or from_pt > 25 or to_pt < 0 or to_pt > 24:
        return {"valid": False, "hit": False, "reason": f"Point out of range ({from_pt}/{to_pt})."}
    if to_pt >= from_pt:
        return {"valid": False, "hit": False, "reason": f"Backwards move: player moves 24 → 1 ({from_pt}/{to_pt})."}
    if board.you_bar > 0 and from_pt != 25:
        return {"valid": False, "hit": False, "reason": "Must enter from the bar before moving other checkers."}
    if board.points[from_pt] <= 0:
        src_name = "the bar" if from_pt == 25 else f"the {from_pt}-point"
        return {"valid": False, "hit": False, "reason": f"No checker on {src_name} (hallucinated checker)."}
    if to_pt == 0:
        if not board.all_in_home_board():
            return {"valid": False, "hit": False, "reason": "Cannot bear off while checkers remain outside home board."}
        return {"valid": True, "hit": False, "reason": "Legal bear-off."}
    if board.points[to_pt] <= -2:
        opp_cnt = -board.points[to_pt]
        return {
            "valid": False,
            "hit": False,
            "reason": f"Blocked: Opponent owns the {to_pt}-point ({opp_cnt} checkers).",
        }
    hit = board.points[to_pt] == -1
    if dice is not None and dice[0] > 0 and dice[1] > 0:
        dist = from_pt - to_pt
        d1, d2 = dice
        possible_dists = {d1, d2, d1 + d2} if d1 != d2 else {d1, d1 * 2, d1 * 3, d1 * 4}
        if dist not in possible_dists:
            return {
                "valid": False,
                "hit": hit,
                "reason": f"Distance {dist} cannot be formed from roll {d1}-{d2}.",
            }
    return {
        "valid": True,
        "hit": hit,
        "reason": f"Legal move {format_point(from_pt)}/{format_point(to_pt)}{'* (hits blot)' if hit else ''}.",
    }
