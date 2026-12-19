"""Unit tests for canonical board state, pip arithmetic, XGID codec, and legal-move rules."""

from app.engine.board import BoardState
from app.engine.moves import apply_move_notation, generate_legal_moves, validate_move_step
from app.engine.xgid import decode_xgid, encode_xgid


def test_opening_board_pips_and_xgid_roundtrip():
    b = BoardState.opening()
    assert b.you_on_board == 15
    assert b.opp_on_board == 15
    assert b.you_pips == 167
    assert b.opp_pips == 167
    assert b.pip_diff == 0
    assert b.is_contact is True

    xgid = encode_xgid(b, cube_value=2, cube_owner=1, dice=(6, 1), score_player=2, score_opp=3, match_length=5)
    decoded = decode_xgid(xgid)
    assert decoded.board.points == b.points
    assert decoded.cube_value == 2
    assert decoded.cube_owner == 1
    assert decoded.dice == (6, 1)
    assert decoded.score_player == 2
    assert decoded.score_opp == 3
    assert decoded.match_length == 5


def test_golden_5_point_hit_and_illegal_blocked_move():
    b = BoardState.from_point_maps(
        you={24: 2, 13: 4, 8: 2, 7: 2, 6: 5},
        opp={1: 1, 5: 1, 12: 4, 15: 1, 17: 2, 19: 4, 21: 2},
    )
    assert b.you_pips == 160
    assert b.opp_pips == 154

    after, steps = apply_move_notation(b, "8/5* 7/5")
    assert len(steps) == 2
    assert steps[0].hit is True
    assert after.points[5] == 2
    assert after.points[7] == 1
    assert after.points[8] == 1
    assert after.opp_bar == 1
    assert after.you_pips == 155
    assert after.opp_pips == 159

    # 24/21 is blocked by Opponent's 2 checkers on 21
    bad = validate_move_step(b, 24, 21, dice=(3, 2))
    assert bad["valid"] is False
    assert "Blocked" in bad["reason"]

    # Ghost checker: 0 checkers on 9-point
    ghost = validate_move_step(b, 9, 6, dice=(3, 2))
    assert ghost["valid"] is False
    assert "No checker" in ghost["reason"]

    # Legal hit on 5
    good = validate_move_step(b, 8, 5, dice=(3, 2))
    assert good["valid"] is True
    assert good["hit"] is True


def test_bar_entry_and_forced_move_generation():
    # Player has 1 checker on bar; opponent blocks 19,20,21,22,23 -> only 24 is open (1-point entry)
    b = BoardState.from_point_maps(
        you={6: 14},
        opp={19: 2, 20: 2, 21: 2, 22: 2, 23: 2, 1: 5},
        you_bar=1,
    )
    # Roll 6-1 -> only 1 can enter on 24, then 6 can play from 24->18 or 6->0? (cannot bear off since checker on 24)
    legal = generate_legal_moves(b, (6, 1))
    assert len(legal) >= 1
    for steps, _ in legal:
        assert steps[0].from_pt == 25 and steps[0].to_pt == 24
