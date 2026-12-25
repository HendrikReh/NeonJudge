"""Conservative checks for explicit counts on the opponent's next roll."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations_with_replacement

from ..engine.board import BoardState
from ..engine.moves import MOVE_TOKEN_RE, apply_move_notation, generate_legal_moves, parse_move_notation

ENTRY = "CODE_BAR_ENTRY_OK"
HIT = "CODE_HIT_ROLLS_OK"
DANCE = "CODE_DANCE_ROLLS_OK"
REPLY_CHECKS = (
    (ENTRY, "Opponent bar entry matches open points"),
    (HIT, "Opponent hitting rolls match legal replies"),
    (DANCE, "Opponent dance counts match blocked entries"),
)


@dataclass(frozen=True)
class ReplyCounts:
    entry: int | None
    dance: int | None
    both: int | None
    hit: int
    double_hit: int


@lru_cache(maxsize=512)
def reply_counts(points: tuple[int, ...]) -> ReplyCounts:
    """Full legal replies, counted once per ordered roll, independent of move order."""
    reply = BoardState(list(points)).swap_sides()
    hit = double_hit = 0
    if -1 in reply.points[1:25]:
        for lo, hi in combinations_with_replacement(range(1, 7), 2):
            # The opponent's bar delta also counts hits on intermediate landings.
            most = max(end.opp_bar - reply.opp_bar for _, end in generate_legal_moves(reply, (lo, hi)))
            weight = 1 if lo == hi else 2
            if most:
                hit += weight
            if most >= 2:
                double_hit += weight

    entry = dance = both = None
    if reply.you_bar:
        # Original numbering: opponent enters on our 1..6. One open die suffices.
        closed = sum(p >= 2 for p in points[1:7])
        dance = closed**2
        entry = 36 - dance
        if reply.you_bar >= 2:
            both = (6 - closed)**2
    return ReplyCounts(entry, dance, both, hit, double_hit)


# Match the count first. A slash alone can be a move. Require a denominator of 36.
_COUNT = re.compile(
    r"(?<![\d./-])(?P<n>\d{1,2})\s*"
    r"(?:(?P<label>hitting|entering|entry|dancing|blocked)\s+)?"
    r"(?:rolls?\s+)?(?:/|(?:out\s+)?of\s+|von\s+)\s*36\b"
    r"(?:\s+(?P<post>hitting|entering|entry|dancing|blocked)\s+rolls?)?"
)
_LABELS = {"hitting": "hit", "entering": "entry", "entry": "entry", "dancing": "dance", "blocked": "dance"}
_EVENTS = (
    ("dance", r"cannot (?:re-?)?enter|denies entry|(?:is |are )?(?:fully )?blocked(?: on the bar)?|danc(?:e[sd]?|ing)|dance (?:rate|count)|"
              r"(?:stay|remain)s? on the bar|fails? to enter|tanz(?:t|en)|bleibt auf der bar"),
    ("both", r"(?:re-?)?enters? both(?: checkers)?"),
    ("entry", r"(?:re-?)?enters?(?: at least one checker)?|(?:bar[- ])?entry(?: rolls?)?|entering rolls?|re-?entry|setzt ein"),
    ("double_hit", r"hits? both(?: blots)?|double[- ]hits?"),
    ("hit", r"hits?(?: (?:you|at least one(?: blot)?))?|a hit|(?:hitting rolls?|shots?)(?: against you)?|trifft|schlägt"),
)
_SUFFIX = r"(?: (?:on|in|with|for|bei|are|is|of|to))?(?: (?:only|just))?\s*\(?\s*$"
_BEFORE = [(kind, re.compile(r"\b(?:" + expr + r")" + _SUFFIX)) for kind, expr in _EVENTS]
_AFTER = re.compile(r"^\s*(?:würfen|würfe)\s+(einsetzen|treffen|schlagen|tanzen)\b")
_SUBJECT = re.compile(r"\b(opponent|opponents|opp|they|their|gegner|you|we|our|your|du|wir)\b")
_SKIP = re.compile(
    r"\b(?:if|would|could|might|hypothetically|not|never|instead of|rather than|before|"
    r"cannot hit|about|roughly|approximately|at most|at least \d+|wenn|nicht|etwa|ungefähr)\b"
)
_COMPARISON = re.compile(
    r"\b(?:versus|vs|compared (?:to|with)|rather than|instead of|whereas|while|"
    r"than (?:after|with)|against the other play)\b"
)
_SPECIFIC = re.compile(r"^\s*(?:rolls?\s+)?(?:from the bar alone|against (?:the|your) \d|on (?:the|your) \d|that hit the)\b")


def _without_asides(text: str) -> str:
    # Preserve move repetitions such as 13/7(2) and the clause containing
    # the number itself (its parentheses straddle the split).
    return re.sub(r"\([^()]*\b(?:compared (?:to|with)|versus|vs)\b[^()]*\)", " ", text)


def _event(m: re.Match, before: str, after: str) -> str | None:
    """Recognize local event phrases only. A specific blot's odds need not equal total shots."""
    # A preceding explanation can contain a negation unrelated to the
    # number (e.g. "not all rolls: the opponent hits on ...").
    before = before.rsplit(":", 1)[-1]
    if _SKIP.search(before) or _SPECIFIC.match(after):
        return None
    subjects = _SUBJECT.findall(before.replace("against you", "").replace("hit you", "hit"))
    if re.match(r"^\s*(?:opponent(?:s)? shots?|shots? against you|hitting rolls? from the opponent)\b", after):
        return "hit"
    if subjects and subjects[-1] in {"you", "we", "our", "your", "du", "wir"}:
        return None
    if re.match(r"^\s*(?:rolls?\s+)?(?:are\s+)?(?:dances|fail to enter)\b", after):
        return "dance"
    if re.match(r"^\s*(?:rolls?\s+)?(?:allow|permit) (?:bar )?(?:re-?)?entry\b", after):
        return "entry"
    label = m["label"] or m["post"]
    if label:
        return _LABELS[label]
    for kind, pattern in _BEFORE:
        if pattern.search(before):
            return kind
    if de := _AFTER.match(after):
        return {"einsetzen": "entry", "treffen": "hit", "schlagen": "hit", "tanzen": "dance"}[de[1]]
    return None


# Entry and later movement are distinct. Only flag explicit causal claims,
# not a static description of checkers behind an outer-board prime.
_FALSE_BLOCK = re.compile(
    r"\b(?:(?:[7-9]|1\d|2[0-4])(?:[- ]point|[-–](?:[7-9]|1\d|2[0-4]) prime)"
    r"|prime \((?:[7-9]|1\d|2[0-4])[-–](?:[7-9]|1\d|2[0-4])\))"
    r"(?:,? which| that)?(?: (?:traps|contains) [\w -]{1,60} and)? (?:blocks?|prevents?|hinders?) (?:the )?"
    r"(?:opponents )?(?:bar[- ]entry|re-?entry)\b"
)


def _plain(text: str) -> str:
    return re.sub(r"[\\*_'\x60]", "", text.lower().replace("’", "'")).replace("cant ", "cannot ")


def legal_reply_boards(
    board: BoardState, dice: tuple[int, int], target: str, contrast: str | None,
) -> Iterator[tuple[str, tuple[int, ...]]]:
    """Do not derive facts from partial, malformed or illegal candidate moves."""
    legal = {tuple(after.points) for _, after in generate_legal_moves(board, dice)}
    for play in (target, contrast):
        if not play or any(not parse_move_notation(m[0]) for m in MOVE_TOKEN_RE.finditer(play)):
            continue
        after, steps = apply_move_notation(board, play)
        points = tuple(after.points)
        if not steps or len(steps) != len(parse_move_notation(play)) or points not in legal:
            continue
        if not after.you_on_board or not after.opp_on_board:
            continue
        yield play, points


_CHECK = {"entry": ENTRY, "both": ENTRY, "hit": HIT, "double_hit": HIT, "dance": DANCE}


def reply_checks(
    board: BoardState, dice: tuple[int, int], target: str | None, contrast: str | None, text: str,
) -> dict[str, list[str]]:
    """One list of contradictions per recognized check. Omit unassessed events."""
    checked: dict[str, list[str]] = {}
    if not target:
        return checked
    text = _plain(text)
    if not _COUNT.search(text) and not _FALSE_BLOCK.search(text):
        return checked
    plays = {_plain(p): pts for p, pts in legal_reply_boards(board, dice, target, contrast)}
    if _plain(target) not in plays:
        return checked
    patterns = {p: re.compile(r"(?<![\w/])" + re.escape(p) + r"(?![\w/])") for p in plays}
    heading = None
    for sentence in re.split(r"[.!?;\n]", text):
        # A standalone notation can be a heading for the next statement.
        parent = heading
        heading = sentence.strip() if sentence.strip() in plays else None
        if _FALSE_BLOCK.search(sentence) and not _SKIP.search(sentence) and any(p[0] < 0 for p in plays.values()):
            checked.setdefault(ENTRY, []).append("Only points 1–6 can block opponent entry from the bar.")
        last = 0
        for m in _COUNT.finditer(sentence):
            before, after = sentence[last:m.start()], sentence[m.end():]
            kind = _event(m, before, after)
            last = m.end()
            if not kind:
                continue
            # A parenthetical comparison modifies the aside, not the following
            # count. A play named beyond the next count belongs to that count.
            prefix = _without_asides(sentence[:m.start()])
            suffix = _without_asides(after)
            next_count = _COUNT.search(suffix)
            if next_count:
                suffix = suffix[:next_count.start()]
            clause = _COMPARISON.split(prefix)[-1] + " " + _COMPARISON.split(suffix)[0]
            scoped = [p for p, pat in patterns.items() if pat.search(clause)]
            scope = scoped or ([parent] if parent and not _COMPARISON.search(sentence) else list(plays))
            # With no clear referent require a contradiction for every plausible move.
            candidates = {p: getattr(reply_counts(plays[p]), kind) for p in scope}
            counts = {v for v in candidates.values() if v is not None}
            if not counts:
                continue
            errors = checked.setdefault(_CHECK[kind], [])
            n = int(m["n"])
            if n not in counts:
                expected = " or ".join(
                    f"{v}/36 after {p}" for p, v in candidates.items() if v is not None
                )
                errors.append(f"{kind}: stated {n}/36, expected {expected}")
    return checked
