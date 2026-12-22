"""
Deterministic Code-Based Evaluators (Hamel Evals FAQ: prefer cheap, deterministic
code assertions for objective domain failures before building LLM judges).
"""

from __future__ import annotations

import re
from functools import lru_cache

from ..engine.board import BoardState
from ..engine.moves import (
    MOVE_TOKEN_RE,
    apply_move_notation,
    generate_legal_moves,
    parse_move_notation,
    validate_move_step,
)
from .reply_rolls import REPLY_CHECKS, reply_checks

# Every deterministic check, in report order: (id, display name).
CODE_CHECKS: tuple[tuple[str, str], ...] = (
    ("CODE_NON_EMPTY", "Non-empty visible response"),
    ("CODE_NO_ILLEGAL_MOVE", "No illegal/blocked moves mentioned"),
    ("CODE_NO_GHOST_CHECKER", "No ghost checkers (moving from empty point)"),
    ("CODE_TARGET_MENTIONED", "Addresses the target checkerplay"),
    ("CODE_PIP_MATH_OK", "Explicit pip counts match canonical board"),
    ("CODE_PIP_DIRECTION_OK", "Pip-race lead/deficit direction matches board"),
    *REPLY_CHECKS,
)
_CHECK_NAMES = dict(CODE_CHECKS)


def _check(check_id: str, passed: bool, details: str, offending: list | None = None) -> dict:
    return {
        "id": check_id,
        "name": _CHECK_NAMES[check_id],
        "passed": passed,
        "details": details,
        "offending_tokens": offending if offending is not None else [],
    }


def _summary(checks: list[dict]) -> dict:
    return {
        "passed": all(c["passed"] for c in checks),
        "failed_count": sum(1 for c in checks if not c["passed"]),
        "checks": checks,
    }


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


# Who makes a move: an opponent subject ("the opponent", "he", "they") after the last
# "you"/"we" in the clause before the token. Possessives ("his blot") do not count.
_OPP_ACTOR_RE = re.compile(r"(?i)\b(?:opponent|opp|he|she|they|villain)\b(?!['\u2019]s)")
# A dice roll named in the sentence ("with a 6-1", "rolls 5-5", "a 6-1 roll", "- 5-2 plays 4/off 4/2");
# bare ranges such as "points 3-6" do not count.
_ROLL_RE = re.compile(
    r"(?i)(?:\b(?:a|an|with|on|roll(?:s|ed)?|throw(?:s|n)?)\s+([1-6])\s*[-\u2013]\s*([1-6])\b)"
    r"|(?:\b([1-6])\s*[-\u2013]\s*([1-6])\s+(?:rolls?|plays?|gives?|moves?|hits?|clears?|covers?)\b)"
)
_SENTENCE_END_RE = re.compile(r"[.!?\n;]")


# A later turn or a hypothetical roll: "next turn you can cover with 6/1", "a 4 gives you 8/4",
# "- **4:** 7/3 twice", "absorb 3s, 2s (3/1)", "6/3 and 6/2 become hitting shots", "with 9/4 made",
# "your next 6s: 8/2".
# These only ever exempt a step that is legal once the target play is made.
_FUTURE_RE = re.compile(
    r"(?i)\b(?:next\s+(?:(?:turn|roll|move|time)s?|[1-9]s)|later(?:\s+on)?|future|following\s+(?:turn|roll)s?|"
    r"subsequent(?:ly)?|afterwards?|eventually|(?:will|would|could|can|might)\s+(?:later|then|soon)|"
    r"threat(?:en|ens)?\s+to|plan(?:s|ning)?\s+to|aim(?:s|ing)?\s+to|shots?|builders?|becomes?|made)\b"
)
_DIE_NUMBER_RE = re.compile(
    r"(?i)(?:\b(?:a|an|any|with\s+a|with\s+an|rolls?\s+(?:of\s+)?a?)\s+(?:[1-6]|ace|deuce|trey|four|five|six)s?\b"
    r"|^[\s>*_-]*[1-6]s?[*_]*\s*:)"
)
# A plural die number labelling the step that follows it in the same clause: "absorb 3s, 2s (3/1)",
# "6s: 13/7", "they play 2s safely (3/1)", "6s hit the blot on 14 with 20/14". A comma, semicolon,
# bracket or other move in between ends the label, and a die after the step ("13/7 leaves only 6s
# to hit") describes shots, not the move.
_PLURAL_DIE_LABEL_RE = re.compile(r"(?i)\b([1-6])s\b[*_]*(?:\s*:)?[^,;:()/\n]{0,40}?\(?\s*$")
# Adjacent point-pair shorthand in prose ("those 12/11 checkers", "from 22/21 to 21/20").
_POINT_PAIR_AFTER_RE = re.compile(r"(?i)^\s+(?:checkers?|points?|pts?|stacks?|anchors?|blots?|pair|area|men)\b")
_POINT_PAIR_BEFORE_RE = re.compile(r"(?i)\b(?:checkers?\s+on|men\s+on|on\s+the|on|from|to)\s+$")
# Two moves in hyphen notation ("12-10/13-11"): the slash separates them, so "10/13" is not a move.
# Slash moves joined by hyphens ("24/22-23/21-22/20") are not matched.
_HYPHEN_MOVE_BEFORE_RE = re.compile(r"(?<![\d/])\d{1,2}[-\u2010\u2011\u2013]$")
_HYPHEN_MOVE_AFTER_RE = re.compile(r"^[-\u2010\u2011\u2013]\d{1,2}(?![\d/])")
# Moves explicitly described as blocked ("24/21 is blocked", "24/22 and 24/19 are blocked").
_BLOCKED_NOTE_AFTER_RE = re.compile(
    r"(?i)^(?:\s*(?:,|and|or)\s*(?:bar|off|\d{1,2})/(?:bar|off|\d{1,2}))*\s+(?:is|are)\s+blocked\b"
)
# Single-checker hit-penalty pip loss ("costs you 24 pips", "costing you **24 pips**", "losing 22 pips"
# from a 1..25 point).
_HIT_PIP_LOSS_BEFORE_RE = re.compile(
    r"(?i)\b(?:cost(?:s|ing)?(?:\s+(?:you|them|him|her|the\s+opponent|us))?|los(?:e|es|ing|t))\s+(?:only\s+|just\s+|about\s+)?[*_]*$"
)
# How far one checker still has to go: "has to travel 24 pips", "24 pips from home", "**22 pips** to go".
_TRAVEL_BEFORE_RE = re.compile(r"(?i)\btravel(?:s|ling|ing)?\s+(?:only\s+|just\s+|about\s+|another\s+)?[*_]*$")
_TRAVEL_AFTER_RE = re.compile(r"(?i)^[*_]*\s+(?:from\s+home\b(?!\s+board)|(?:left\s+)?to\s+(?:go|travel)\b)")
_NAMED_POINT_RE = re.compile(r"(?i)\b(\d{1,2})[-\s\u2010\u2011\u2013]?(?:point|pt)\b")


def _reachable_distances(dice: tuple[int, int]) -> set:
    d1, d2 = dice
    if not (1 <= d1 <= 6 and 1 <= d2 <= 6):
        return set()
    return {d1, d1 * 2, d1 * 3, d1 * 4} if d1 == d2 else {d1, d2, d1 + d2}


def _labelled_by_plural_die(clause_before: str, from_pt: int, to_pt: int) -> bool:
    """The step directly follows a plural die number ("2s (3/1)") and moves exactly that die."""
    m = _PLURAL_DIE_LABEL_RE.search(clause_before)
    if not m:
        return False
    die = int(m.group(1))
    return from_pt - to_pt == die if to_pt > 0 else from_pt <= die


def _is_continuation(
    board: BoardState,
    after_board: BoardState,
    dice: tuple[int, int],
    from_pt: int,
    to_pt: int,
    sentence: str,
    clause_before: str,
) -> bool:
    """
    A step that is legal only once the target play is made counts as its continuation when the sentence
    talks about a later turn, when a plural die number labels it ("2s (3/1)"), or when it moves on from a
    point the target play landed on by a distance this roll can make. Other after-board-only steps
    (e.g. 13/7 on a 3-2, even in "13/7 leaves only 6s to hit") are wrong for the current roll.
    """
    if not validate_move_step(after_board, from_pt, to_pt, dice=None)["valid"]:
        return False
    if (
        _FUTURE_RE.search(sentence)
        or _DIE_NUMBER_RE.search(sentence)
        or _other_rolls(sentence, dice)
        or _labelled_by_plural_die(clause_before, from_pt, to_pt)
    ):
        return True
    landed = 1 <= from_pt <= 24 and after_board.points[from_pt] > max(0, board.points[from_pt])
    distance = from_pt - to_pt if to_pt > 0 else None
    return landed and distance in _reachable_distances(dice)


def _sentence_around(text: str, start: int, end: int) -> tuple[str, str]:
    """(clause before the token, whole sentence containing it)."""
    left = max((m.end() for m in _SENTENCE_END_RE.finditer(text, 0, start)), default=0)
    right_m = _SENTENCE_END_RE.search(text, end)
    right = right_m.start() if right_m else len(text)
    return text[left:start], text[left:right]


def _is_checker_distance(text: str, start: int, end: int, pips: int, boards: tuple[BoardState, ...]) -> bool:
    """
    `text[start:end]` ("24 pips") is the distance home of a checker that stands on a point named in
    the same sentence: `n` for the player's checkers and `25 - n` for the opponent's.
    """
    if not (_TRAVEL_BEFORE_RE.search(text[max(0, start - 40):start]) or _TRAVEL_AFTER_RE.match(text[end:end + 30])):
        return False
    _, sentence = _sentence_around(text, start, end)
    points = {int(n) for n in _NAMED_POINT_RE.findall(sentence) if 1 <= int(n) <= 24}
    return any(
        (b.points[n] > 0 and pips == n) or (b.points[n] < 0 and pips == 25 - n)
        for b in boards
        for n in points
    )


def _is_opponent_move(clause_before: str) -> bool:
    opp = list(_OPP_ACTOR_RE.finditer(clause_before))
    if not opp:
        return False
    you = list(_YOU_SUBJECT_RE.finditer(clause_before))
    return not you or opp[-1].start() > you[-1].start()


def _other_rolls(sentence: str, dice: tuple[int, int]) -> list[tuple[int, int]]:
    """Rolls named in the sentence that differ from the actual dice (hypotheticals)."""
    actual = tuple(sorted(dice))
    rolls = []
    for m in _ROLL_RE.finditer(sentence):
        a, b = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        roll = (int(a), int(b))
        if tuple(sorted(roll)) != actual:
            rolls.append(roll)
    return rolls


def _plausible_opponent_step(board: BoardState, after_board: BoardState, from_pt: int, to_pt: int) -> bool:
    """
    An opponent move is plausible if it is legal in the opponent's own numbering (before or after
    our play), or if it is written in our numbering and starts on a point the opponent occupies.
    """
    for b in (board, after_board):
        if validate_move_step(b.swap_sides(), from_pt, to_pt, dice=None)["valid"]:
            return True
        if 1 <= from_pt <= 24 and b.points[from_pt] < 0:
            return True
    return False


# Text allowed between consecutive move tokens that together spell one play
# (e.g. "16/10 10/6", "16/10, 10/6", "**16/10** and **10/6**").
_TOKEN_GAP_RE = re.compile(r"(?i)^[\s,;&+*_`]*(?:(?:and|then|plus)[\s,;&+*_`]*)?$")
_MAX_PLAY_STEPS = 4


def _resulting_points(board: BoardState, pairs: list[tuple[int, int]]) -> tuple[int, ...] | None:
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
        literal = target_move.strip().lower().replace("\\*", "").replace("*", "")
        norm_text = text.lower().replace("\\*", "").replace("*", "")
        return bool(literal) and re.search(rf"(?<![\w/]){re.escape(literal)}(?![\w/])", norm_text) is not None

    tokens = []
    for m in MOVE_TOKEN_RE.finditer(text):
        pairs = parse_move_notation(m.group(0))
        if pairs and all(t < f for f, t in pairs):
            tokens.append((m.start(), m.end(), pairs))

    for i in range(len(tokens)):
        pairs: list[tuple[int, int]] = []
        for j in range(i, len(tokens)):
            if j > i and not _TOKEN_GAP_RE.match(text[tokens[j - 1][1]:tokens[j][0]]):
                break
            pairs = pairs + tokens[j][2]
            if len(pairs) > _MAX_PLAY_STEPS:
                break
            if _resulting_points(board, pairs) == target_points:
                return True
    return False


def _detect_pip_direction_flips(text: str, board: BoardState, after_board: BoardState) -> list[str]:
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

    flips: list[str] = []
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


def _parse_landing(part: str) -> int | None:
    p_ = part.replace("\\*", "").replace("*", "").lower()
    return 0 if p_ == "off" else (int(p_) if p_.isdigit() else None)


@lru_cache(maxsize=1024)
def _legal_step_pairs(points: tuple[int, ...], dice: tuple[int, int]) -> frozenset[tuple[int, int]]:
    """(from, to) of every step in a legal play. Cached: a review session asks once per response, not per position."""
    return frozenset(
        (s.from_pt, s.to_pt)
        for move_steps, _ in generate_legal_moves(BoardState(list(points)), dice)
        for s in move_steps
    )


def classify_move_tokens(
    board: BoardState,
    dice: tuple[int, int],
    text: str,
    after_board: BoardState,
) -> list[dict]:
    """
    Every move token the code checks read in `text`, with a verdict per step. Single source of
    truth for CODE_NO_ILLEGAL_MOVE / CODE_NO_GHOST_CHECKER and for the review page's hover
    highlighting. Fractions ("15/36") and prose point lists ("4/6/8/11/13") are not move tokens.

    Each span: {start, end, raw, steps: [{from, to, status, hit, reason}]} with status one of
    legal | continuation | opponent | other_roll | ghost | illegal.
    """
    spans: list[dict] = []
    legal_step_pairs = _legal_step_pairs(tuple(board.points), tuple(dice))
    valid_die_steps = {dice[0], dice[1]} if (1 <= dice[0] <= 6 and 1 <= dice[1] <= 6) else set()

    for m in MOVE_TOKEN_RE.finditer(text):
        raw_tok = m.group(1)
        if _HYPHEN_MOVE_BEFORE_RE.search(text[max(0, m.start() - 4):m.start()]) and _HYPHEN_MOVE_AFTER_RE.match(
            text[m.end():m.end() + 4]
        ):
            continue
        # Skip obvious fractions like "15/36" or bolded "**20/36**" (denominator > 24)
        parts = raw_tok.split("/")
        if len(parts) == 2:
            p0 = parts[0].replace("\\*", "").rstrip("*")
            p1 = parts[1].replace("\\*", "").rstrip("*")
            if p0.isdigit() and p1.isdigit():
                a, b = int(p0), int(p1)
                if a > 25 or b > 25:
                    continue
                # Skip explicit probability/fraction ratios like "1/2", "3/4", "2/5"
                if a < b and b in (2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 36):
                    continue
                # Skip full small fractions & doubles shorthand ("6/6 home board", "home_pts=6/6", "4/4")
                if a == b and 1 <= b <= 6:
                    continue
                # Skip adjacent point-pair shorthand in prose ("12/11 checkers", "from 22/21 to 21/20")
                if 1 <= a <= 24 and 1 <= b <= 24 and abs(a - b) == 1:
                    after_tok = text[m.end():m.end() + 24]
                    before_tok = text[max(0, m.start() - 24):m.start()]
                    if _POINT_PAIR_AFTER_RE.match(after_tok):
                        continue
                    if 1 not in dice and _POINT_PAIR_BEFORE_RE.search(before_tok):
                        continue

        steps = parse_move_notation(raw_tok)
        if not steps:
            continue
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

        # Landing points the token marks as hits ("8/5*", "24/20*/18"); unmarked blots are not claimed.
        marked_hits = {_parse_landing(p_) for p_ in parts[1:] if "*" in p_}
        step_verdicts: list[dict] = []
        for from_pt, to_pt in steps:
            label = f"{'bar' if from_pt == 25 else from_pt}/{'off' if to_pt == 0 else to_pt}"
            hit = 1 <= to_pt <= 24 and board.points[to_pt] == -1 and to_pt in marked_hits
            if (from_pt, to_pt) in legal_step_pairs:
                status, reason = "legal", f"Legal move {label}{'* (hits blot)' if hit else ''}."
            else:
                res = validate_move_step(board, from_pt, to_pt, dice=dice)
                clause_before, sentence = _sentence_around(text, m.start(), m.end())
                if res["valid"]:
                    status, reason = "legal", f"Legal move {label}{'* (hits blot)' if hit else ''}."
                # Legal only after the target play: a later-turn plan or a chained continuation of it
                elif _is_continuation(board, after_board, dice, from_pt, to_pt, sentence, clause_before):
                    status, reason = "continuation", f"Legal as a continuation after the target play ({label})."
                else:
                    roll = next(
                        (r for r in _other_rolls(sentence, dice) if validate_move_step(board, from_pt, to_pt, dice=r)["valid"]),
                        None,
                    )
                    if _is_opponent_move(clause_before) and _plausible_opponent_step(board, after_board, from_pt, to_pt):
                        status, reason, hit = "opponent", f"Opponent's move {label}: not checked as a move of yours.", False
                    elif roll is not None:
                        status, reason = "other_roll", f"Legal with the {roll[0]}-{roll[1]} named in this sentence ({label})."
                    elif "Blocked:" in res["reason"] and _BLOCKED_NOTE_AFTER_RE.match(text[m.end():m.end() + 60]):
                        status, reason = "other_roll", f"Accurately notes that {label} is blocked."
                    else:
                        reason = res["reason"]
                        if "No checker" in reason and _FUTURE_RE.search(sentence):
                            # A later turn starts from the target play, where the checker may exist but be blocked.
                            later = validate_move_step(after_board, from_pt, to_pt, dice=None)["reason"]
                            reason = later if "Blocked:" in later else reason
                        status = "ghost" if "No checker" in reason else "illegal"
            step_verdicts.append({"from": from_pt, "to": to_pt, "status": status, "hit": hit, "reason": reason})
        spans.append({"start": m.start(), "end": m.end(), "raw": raw_tok, "steps": step_verdicts})
    return spans


def _utf16_offset(text: str, index: int) -> int:
    """UTF-16 code-unit offset of a Python string index (what JavaScript string indices use)."""
    return len(text[:index].encode("utf-16-le", "surrogatepass")) // 2


def hover_spans(board: BoardState, dice: tuple[int, int], target_move: str, text: str) -> list[dict]:
    """
    Move-token spans for the review page, in JavaScript (UTF-16) offsets, shaped like the
    frontend HoverInspect: {start, end, type: move|illegal, from, to, hit, label, reason}.
    """
    if not text or not text.strip():
        return []
    after_board, _ = apply_move_notation(board, target_move)
    out = []
    for span in classify_move_tokens(board, dice, text, after_board):
        steps = span["steps"]
        if not steps:
            continue
        bad = next((st for st in steps if st["status"] in ("ghost", "illegal")), None)
        shown = bad or steps[0]
        out.append({
            "start": _utf16_offset(text, span["start"]),
            "end": _utf16_offset(text, span["end"]),
            "type": "illegal" if bad else "move",
            "from": steps[0]["from"],
            "to": steps[-1]["to"],
            "hit": any(st["hit"] for st in steps),
            "label": text[span["start"]:span["end"]],
            "reason": shown["reason"] if bad or len(steps) == 1 else "; ".join(st["reason"] for st in steps),
        })
    return out


def run_code_checks(
    board: BoardState,
    dice: tuple[int, int],
    target_move: str | None,
    response_text: str,
    contrast_move: str | None = None,
) -> dict:
    """
    Run deterministic backgammon code-based assertions on an LLM response.
    `target_move` is the play the response should explain; in `choose_move` runs it is the model's own
    chosen play, and None when the response committed to no move.

    1. CODE_NO_ILLEGAL_MOVE: No move token in the response violates board occupancy,
       bar entry, opponent-blocked points, bear-off rules, or dice distance.
    2. CODE_NO_GHOST_CHECKER: Specifically flags moving from an empty point.
    3. CODE_TARGET_MENTIONED: Verifies the response actually addresses `target_move`.
    4. CODE_PIP_MATH_OK: Any explicit `NNN pips` claim must match canonical before/after pip counts.

    Explicit opponent entry, hit and dance counts are checked against legal reply rolls.

    A move token that fails the player-side checks is not flagged when its sentence explains it:
    a move given to the opponent that is plausible for them (in either numbering), or a move for
    a different named roll ("with a 6-1 you'd play 8/2 6/5") that is legal with that roll.
    Context only ever clears a flag, it never adds one.
    """
    text = response_text or ""
    is_empty = not text.strip()
    after_board, _ = apply_move_notation(board, target_move or "")

    if is_empty:
        empty_details = {
            "CODE_NON_EMPTY": "Empty response (no visible answer emitted).",
            "CODE_TARGET_MENTIONED": f"Did not explicitly reference `{target_move or 'a move'}` (empty response).",
        }
        return _summary([
            _check(cid, False, empty_details.get(cid, "Cannot verify: empty response."))
            for cid, _ in CODE_CHECKS
        ])

    illegal_moves: list[dict] = []
    ghost_checkers: list[dict] = []
    for span in classify_move_tokens(board, dice, text, after_board):
        for st in span["steps"]:
            if st["status"] in ("ghost", "illegal"):
                entry = {"token": span["raw"], "from": st["from"], "to": st["to"], "reason": st["reason"]}
                (ghost_checkers if st["status"] == "ghost" else illegal_moves).append(entry)

    # 3. Target move coverage (board-equivalent notation, not substring match)
    target_ok = target_move is not None and _mentions_target_play(board, target_move, text)
    if target_move is None:
        target_detail = "No `MOVE:` line naming a chosen play."
    elif target_ok:
        target_detail = f"Mentions target play `{target_move}`."
    else:
        target_detail = f"Did not explicitly reference `{target_move}`."

    # 4. Explicit pip count consistency (before, after target_move, and after contrast_move when provided)
    valid_pips = {
        board.you_pips,
        board.opp_pips,
        after_board.you_pips,
        after_board.opp_pips,
        abs(board.pip_diff),
        abs(after_board.pip_diff),
    }
    if contrast_move:
        after_contrast, applied_contrast = apply_move_notation(board, contrast_move)
        if applied_contrast:
            valid_pips.update({
                after_contrast.you_pips,
                after_contrast.opp_pips,
                abs(after_contrast.pip_diff),
            })
    bad_pips: list[int] = []
    for pm in PIP_CLAIM_RE.finditer(text):
        claimed = int(pm.group(1))
        if claimed >= 20 and claimed not in valid_pips:
            # Allow single-checker bar-hit penalty distances ("costs you 24 pips" from the 1-pt)
            if claimed <= 25 and _HIT_PIP_LOSS_BEFORE_RE.search(text[max(0, pm.start() - 40):pm.start()]):
                continue
            # Allow the distance of a checker on a named point ("a man on the 24-point has to travel 24 pips")
            if _is_checker_distance(text, pm.start(), pm.end(), claimed, (board, after_board)):
                continue
            bad_pips.append(claimed)

    # 5. Pip-race lead/deficit direction (catches PIP_RACE_FLIP: lower pips = ahead)
    pip_flips = _detect_pip_direction_flips(text, board, after_board)

    checks = [
        _check("CODE_NON_EMPTY", True, "Response contains visible explanation text."),
        _check(
            "CODE_NO_ILLEGAL_MOVE",
            not illegal_moves,
            "All mentioned moves are legal."
            if not illegal_moves
            else "; ".join(f"{e['token']} ({e['reason']})" for e in illegal_moves[:3]),
            illegal_moves,
        ),
        _check(
            "CODE_NO_GHOST_CHECKER",
            not ghost_checkers,
            "No empty-point moves detected."
            if not ghost_checkers
            else "; ".join(f"{e['token']} ({e['reason']})" for e in ghost_checkers[:3]),
            ghost_checkers,
        ),
        _check(
            "CODE_TARGET_MENTIONED",
            target_ok,
            target_detail,
        ),
        _check(
            "CODE_PIP_MATH_OK",
            not bad_pips,
            "All stated pip counts match canonical before/after values."
            if not bad_pips
            else f"Stated pip count(s) {bad_pips} do not match canonical values {sorted(valid_pips)}.",
            bad_pips,
        ),
        _check(
            "CODE_PIP_DIRECTION_OK",
            not pip_flips,
            "No pip-race lead/deficit inversion detected." if not pip_flips else "; ".join(pip_flips[:3]),
            pip_flips,
        ),
    ]
    replies = reply_checks(board, dice, target_move, contrast_move, text)
    for cid, _ in REPLY_CHECKS:
        errors = replies.get(cid, [])
        detail = "Explicit reply counts verified." if cid in replies else "No unambiguous count to verify."
        checks.append(_check(cid, not errors, "; ".join(errors[:3]) or detail, errors))
    return _summary(checks)
