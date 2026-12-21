"""Canonical backgammon board state representation and pip arithmetic."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass
class BoardState:
    """
    26-slot canonical backgammon board from the perspective of the player on roll.
    - Index 0: Opponent's bar (stored as <= 0)
    - Indices 1..24: Board points (player on roll moves 24 -> 1; >0 = player, <0 = opponent)
    - Index 25: Player-on-roll's bar (stored as >= 0)
    Checkers borne off are derived as (15 - sum_on_board).
    """

    points: List[int]

    def __post_init__(self) -> None:
        if len(self.points) != 26:
            raise ValueError(f"BoardState requires 26 slots, got {len(self.points)}")
        self.points = [int(v) for v in self.points]

    @classmethod
    def opening(cls) -> "BoardState":
        pts = [0] * 26
        # Player on roll (+) moves 24 -> 1
        pts[24] = 2
        pts[13] = 5
        pts[8] = 3
        pts[6] = 5
        # Opponent (-) moves 1 -> 24
        pts[1] = -2
        pts[12] = -5
        pts[17] = -3
        pts[19] = -5
        return cls(pts)

    @classmethod
    def from_point_maps(
        cls,
        you: Dict[int, int],
        opp: Dict[int, int],
        you_bar: int = 0,
        opp_bar: int = 0,
    ) -> "BoardState":
        pts = [0] * 26
        pts[0] = -abs(opp_bar)
        pts[25] = abs(you_bar)
        for pt, cnt in you.items():
            if 1 <= int(pt) <= 24 and cnt > 0:
                pts[int(pt)] = int(cnt)
        for pt, cnt in opp.items():
            if 1 <= int(pt) <= 24 and cnt > 0:
                pts[int(pt)] = -int(cnt)
        return cls(pts)

    def clone(self) -> "BoardState":
        # Skips __post_init__: these points are already validated, and move generation clones constantly.
        copy = object.__new__(BoardState)
        copy.points = self.points[:]
        return copy

    def swap_sides(self) -> "BoardState":
        """Flip perspective so the opponent becomes the player on roll."""
        return BoardState([-self.points[25 - i] for i in range(26)])

    @property
    def you_bar(self) -> int:
        return max(0, self.points[25])

    @property
    def opp_bar(self) -> int:
        return max(0, -self.points[0])

    @property
    def you_on_board(self) -> int:
        return self.you_bar + sum(v for v in self.points[1:25] if v > 0)

    @property
    def opp_on_board(self) -> int:
        return self.opp_bar + sum(-v for v in self.points[1:25] if v < 0)

    @property
    def you_off(self) -> int:
        return max(0, 15 - self.you_on_board)

    @property
    def opp_off(self) -> int:
        return max(0, 15 - self.opp_on_board)

    @property
    def you_pips(self) -> int:
        total = self.you_bar * 25
        for pt in range(1, 25):
            if self.points[pt] > 0:
                total += pt * self.points[pt]
        return total

    @property
    def opp_pips(self) -> int:
        total = self.opp_bar * 25
        for pt in range(1, 25):
            if self.points[pt] < 0:
                total += (25 - pt) * (-self.points[pt])
        return total

    @property
    def pip_diff(self) -> int:
        return self.you_pips - self.opp_pips

    @property
    def is_contact(self) -> bool:
        """True if any player checker is still behind (higher index than) any opponent checker."""
        if self.you_bar > 0 or self.opp_bar > 0:
            return True
        max_you = max((pt for pt in range(1, 25) if self.points[pt] > 0), default=0)
        min_opp = min((pt for pt in range(1, 25) if self.points[pt] < 0), default=25)
        return max_you > min_opp

    def all_in_home_board(self) -> bool:
        if self.you_bar > 0:
            return False
        return all(self.points[pt] <= 0 for pt in range(7, 25))

    def highest_player_point(self) -> int:
        if self.you_bar > 0:
            return 25
        for pt in range(24, 0, -1):
            if self.points[pt] > 0:
                return pt
        return 0

    def to_dict(self) -> dict:
        you_map = {str(pt): self.points[pt] for pt in range(1, 25) if self.points[pt] > 0}
        opp_map = {str(pt): -self.points[pt] for pt in range(1, 25) if self.points[pt] < 0}
        return {
            "points": list(self.points),
            "you": you_map,
            "opp": opp_map,
            "you_bar": self.you_bar,
            "opp_bar": self.opp_bar,
            "you_off": self.you_off,
            "opp_off": self.opp_off,
            "you_pips": self.you_pips,
            "opp_pips": self.opp_pips,
            "pip_diff": self.pip_diff,
            "is_contact": self.is_contact,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "BoardState":
        if "points" in data and isinstance(data["points"], list) and len(data["points"]) == 26:
            return cls(data["points"])
        you = {int(k): int(v) for k, v in data.get("you", {}).items()}
        opp = {int(k): int(v) for k, v in data.get("opp", {}).items()}
        return cls.from_point_maps(
            you=you,
            opp=opp,
            you_bar=int(data.get("you_bar", 0)),
            opp_bar=int(data.get("opp_bar", 0)),
        )
