"""
The starter failure taxonomy: one definition per concept, used by the seeders, the cluster
suggestions of Axial Coding and the mock judge.

Older benchmarks may hold a concept under another code (`aliases`). Stored codes are never renamed;
suggestions point at the mode the benchmark already has instead of proposing a second one.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class StarterMode:
    code: str
    name: str
    severity: str  # 'blocker' | 'tolerable'
    definition: str
    keywords: tuple[str, ...]  # words in open-coding notes and annotations that suggest this mode
    aliases: tuple[str, ...] = ()
    seeded: bool = True  # part of every seeded benchmark; the others are only suggested from notes


STARTER_MODES = (
    StarterMode(
        code="ILLEGAL_MOVE",
        name="Suggests illegal or blocked move",
        severity="blocker",
        definition="Model proposes or compares against a move blocked by opponent or impossible for the roll.",
        keywords=("illegal", "blocked", "owns the", "occupied", "cannot move to", "impossible move"),
    ),
    StarterMode(
        code="BOARD_HALLUC",
        name="Hallucinates board state / checker count",
        severity="blocker",
        definition="Model misreads checker locations, bar occupancy, or falsely claims zero blots/shots.",
        keywords=(
            "zero blot", "no blot", "ghost", "hallucinat", "empty point", "covered", "still has", "wrong checker",
        ),
        aliases=("BLOT_HALLUC", "BLOT_HALLUCINATION"),
    ),
    StarterMode(
        code="PIP_RACE_FLIP",
        name="Reverses pip-race lead/deficit",
        severity="blocker",
        definition=(
            "Model states the player is ahead in the pip race when behind (or vice versa), or miscomputes pip totals."
        ),
        keywords=("pip",),
    ),
    StarterMode(
        code="SCORE_BLIND",
        name="Ignores decisive match-score / DMP / Crawford factor",
        severity="tolerable",
        definition=(
            "Explanation omits or contradicts Gammon-Go, Gammon-Save, Crawford, or DMP match-score implications."
        ),
        keywords=("gammon", "score", "dmp", "crawford", "away", "cube", "match"),
        aliases=("SCORE_OMIT", "SCORE_BLINDNESS"),
    ),
    StarterMode(
        code="SHOT_MATH",
        name="Incorrect shot or dice math",
        severity="blocker",
        definition="Model states wrong return-shot counts, hitting probabilities or other dice arithmetic.",
        keywords=("shot", "direct", "combo", "out of 36", "math", "count"),
        aliases=("PIP_SHOT_MATH",),
        seeded=False,
    ),
    StarterMode(
        code="GENERIC_BOILERPLATE",
        name="Generic backgammon clichés without concrete contrast",
        severity="tolerable",
        definition="Response recites generic backgammon maxims instead of comparing concrete candidate trade-offs.",
        keywords=(
            "generic", "vague", "fluff", "cliché", "universally", "superficial", "doesn't contrast", "no contrast",
        ),
        seeded=False,
    ),
)

_CANONICAL = {alias: mode.code for mode in STARTER_MODES for alias in mode.aliases}


def canonical_code(code: str) -> str:
    """The starter code for `code`, resolving the spellings older versions used."""
    return _CANONICAL.get(code.upper(), code.upper())


def existing_code(mode: StarterMode, codes: Iterable[str]) -> str | None:
    """The code under which a benchmark already has this mode, preferring the current spelling."""
    present = set(codes)
    return next((c for c in (mode.code, *mode.aliases) if c in present), None)
