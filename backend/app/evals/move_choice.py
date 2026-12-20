"""
Blind move selection (`choose_move` framing): score the model's chosen play by engine equity loss.

The prompt shows the position only (no target, contrast or candidate list) and asks for a first line
`MOVE: <notation>`. The chosen play is identified by its resulting board, so any notation of the same
play (`13/8` vs `13/10/8`, reordered halves) maps to the same candidate. Deterministic and zero-cost.

Statuses:
- `best`      the engine's top play (equity loss 0)
- `listed`    another analysed candidate: loss = its equity difference to the best play
- `unlisted`  legal but outside the analysed candidates: loss is at least the worst listed loss
              (`lower_bound` true), so it is scored with that bound
- `unscored`  legal, but the position has no equities to score against
- `illegal`   not a legal play for this roll (wrong dice, blocked point, partial play, a step that
              cannot be played such as a checker from an empty point, ...)
- `missing`   no `MOVE:` line with a move was found
"""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

from ..engine.analysis import expand_candidates
from ..engine.board import BoardState
from ..engine.moves import MOVE_TOKEN_RE, apply_move_notation, generate_legal_moves, parse_move_notation

BLUNDER_THRESHOLD = 0.080

_MOVE_LINE_RE = re.compile(r"^[\s>*_#-]*(?:best\s+|chosen\s+|my\s+)?move\s*[*_]*\s*[:=\-]\s*(.+)$", re.IGNORECASE | re.MULTILINE)
_NO_MOVE_RE = re.compile(r"\b(?:cannot move|can't move|no (?:legal )?move|dance[sd]?|pass)\b", re.IGNORECASE)


def extract_chosen_move(text: str) -> Optional[str]:
    """The move on the first `MOVE: ...` line, normalised to its move tokens (None if absent)."""
    m = _MOVE_LINE_RE.search(text or "")
    if not m:
        return None
    line = m.group(1)
    tokens = [t.group(0).strip().rstrip(".,;") for t in MOVE_TOKEN_RE.finditer(line)]
    if tokens:
        return " ".join(tokens)
    if _NO_MOVE_RE.search(line):
        return "cannot move"
    return None


def _legal_boards(board: BoardState, dice: Tuple[int, int]) -> List[List[int]]:
    return [after.points for _, after in generate_legal_moves(board, dice)]


def _play_every_step(board: BoardState, chosen: str) -> Optional[BoardState]:
    """
    The board after playing every step of `chosen`, or None if any step cannot be played.
    apply_move_notation skips unplayable steps (empty point, empty bar) and parse_move_notation drops
    tokens that are not points, so without this check "8/5 6/5 4/3" would be scored as "8/5 6/5".
    """
    if chosen == "cannot move":
        return board.clone()
    tokens = [m.group(0) for m in MOVE_TOKEN_RE.finditer(chosen)]
    if any(not parse_move_notation(tok) for tok in tokens):
        return None
    after, applied = apply_move_notation(board, chosen)
    return after if len(applied) == len(parse_move_notation(chosen)) else None


def score_move_choice(board: BoardState, dice: Tuple[int, int], candidates: List[dict], text: str) -> dict:
    chosen = extract_chosen_move(text)
    result = {
        "chosen": chosen,
        "status": "missing",
        "matched_move": None,
        "rank": None,
        "equity_loss": None,
        "lower_bound": False,
        "blunder": None,
    }
    if chosen is None:
        return result

    after = _play_every_step(board, chosen)
    if after is None or after.points not in _legal_boards(board, dice):
        result["status"] = "illegal"
        return result

    expanded = expand_candidates(board, candidates)
    scored = [c for c in expanded if c.get("equity") is not None or c.get("diff") is not None]
    match = next((c for c in expanded if c["resulting_board"]["points"] == after.points), None)

    def loss_of(c: dict) -> Optional[float]:
        if c.get("diff") is not None:
            return abs(float(c["diff"]))
        best_eq = max(float(x["equity"]) for x in scored if x.get("equity") is not None)
        return best_eq - float(c["equity"]) if c.get("equity") is not None else None

    if match is not None:
        result["matched_move"] = match["move"]
        result["rank"] = match.get("rank")
        loss = loss_of(match) if match in scored else None
        if loss is None:
            result["status"] = "unscored"
            return result
        result["equity_loss"] = round(loss, 3)
        result["status"] = "best" if result["equity_loss"] == 0 else "listed"
    elif scored:
        result["status"] = "unlisted"
        result["lower_bound"] = True
        result["equity_loss"] = round(max(loss_of(c) or 0.0 for c in scored), 3)
    else:
        result["status"] = "unscored"
        return result

    result["blunder"] = result["equity_loss"] >= BLUNDER_THRESHOLD
    return result
