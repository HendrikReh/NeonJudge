"""XGID encoder/decoder for canonical backgammon position exchange."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

from .board import BoardState


@dataclass
class XGIDPosition:
    board: BoardState
    cube_value: int = 1
    cube_owner: int = 0  # 0=centered, 1=player on roll, -1=opponent
    turn: int = 1
    dice: Tuple[int, int] = (0, 0)
    score_player: int = 0
    score_opp: int = 0
    crawford: bool = False
    match_length: int = 0  # 0 = money game
    max_cube: int = 8

    def on_roll_view(self) -> Tuple[BoardState, int, int, int]:
        """(board, cube_owner, score_player, score_opp) seen by the player on roll (flips turn=-1 XGIDs)."""
        if self.turn == -1:
            return self.board.swap_sides(), -self.cube_owner, self.score_opp, self.score_player
        return self.board, self.cube_owner, self.score_player, self.score_opp

    def canonical(self, *, dice: Optional[Tuple[int, int]] = None, match_length: Optional[int] = None) -> str:
        """The XGID seen by the player on roll (turn=1); `dice` and `match_length` override the decoded values."""
        board, cube_owner, score_player, score_opp = self.on_roll_view()
        return encode_xgid(
            board=board,
            cube_value=self.cube_value,
            cube_owner=cube_owner,
            turn=1,
            dice=self.dice if dice is None else dice,
            score_player=score_player,
            score_opp=score_opp,
            crawford=self.crawford,
            match_length=self.match_length if match_length is None else match_length,
            max_cube=self.max_cube,
        )


def _count_to_char(val: int) -> str:
    if val == 0:
        return "-"
    if val > 0:
        return chr(ord("A") + min(val, 15) - 1)
    return chr(ord("a") + min(-val, 15) - 1)


def _char_to_count(ch: str) -> int:
    if ch == "-":
        return 0
    if "A" <= ch <= "O":
        return ord(ch) - ord("A") + 1
    if "a" <= ch <= "o":
        return -(ord(ch) - ord("a") + 1)
    raise ValueError(f"Invalid XGID board character: {ch!r}")


def encode_xgid(
    board: BoardState,
    cube_value: int = 1,
    cube_owner: int = 0,
    turn: int = 1,
    dice: Optional[Tuple[int, int]] = None,
    score_player: int = 0,
    score_opp: int = 0,
    crawford: bool = False,
    match_length: int = 0,
    max_cube: int = 8,
) -> str:
    board_str = "".join(_count_to_char(v) for v in board.points)
    cube_exp = 0
    v = max(1, cube_value)
    while (1 << cube_exp) < v and cube_exp < 12:
        cube_exp += 1
    dice_str = f"{dice[0]}{dice[1]}" if dice and dice[0] > 0 and dice[1] > 0 else "00"
    craw_flag = 1 if crawford else 0
    return (
        f"XGID={board_str}:{cube_exp}:{cube_owner}:{turn}:{dice_str}:"
        f"{score_player}:{score_opp}:{craw_flag}:{match_length}:{max_cube}"
    )


def decode_xgid(xgid: str) -> XGIDPosition:
    raw = xgid.strip()
    if raw.startswith("XGID="):
        raw = raw[5:]
    parts = raw.split(":")
    if len(parts) < 10 or len(parts[0]) != 26:
        raise ValueError(f"Malformed XGID string: {xgid!r}")
    points = [_char_to_count(ch) for ch in parts[0]]
    cube_exp = int(parts[1])
    cube_owner = int(parts[2])
    turn = int(parts[3])
    dice_raw = parts[4]
    if len(dice_raw) == 2 and dice_raw.isdigit():
        dice = (int(dice_raw[0]), int(dice_raw[1]))
    else:
        dice = (0, 0)
    score_player = int(parts[5])
    score_opp = int(parts[6])
    crawford = bool(int(parts[7]))
    match_length = int(parts[8])
    max_cube = int(parts[9])
    return XGIDPosition(
        board=BoardState(points),
        cube_value=1 << max(0, cube_exp),
        cube_owner=cube_owner,
        turn=turn,
        dice=dice,
        score_player=score_player,
        score_opp=score_opp,
        crawford=crawford,
        match_length=match_length,
        max_cube=max_cube,
    )


def canonical_xgid(xgid: str) -> str:
    """`xgid` normalised to the player on roll, so both sides' encodings of a position compare equal."""
    return decode_xgid(xgid).canonical()
