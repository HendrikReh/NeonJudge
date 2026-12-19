"""Shared candidate/position helpers used by all parsers, seeders and gnubg (NeonJudge-xn1.6)."""

from app.engine.analysis import (
    away_count,
    candidate_from_notation,
    normalize_zero,
    played_equity_loss,
    rank_candidates,
    summarize_analysis,
)
from app.engine.board import BoardState
from app.engine.moves import apply_move_notation
from app.engine.xgid import decode_xgid, encode_xgid


def test_normalize_zero_and_away_count():
    assert str(normalize_zero(-0.0)) == "0.0"
    assert normalize_zero(-0.25) == -0.25
    assert away_count(13, 3) == 10
    assert away_count(5, 7) == 0
    assert away_count(0, 3) == 0


def test_rank_candidates_sorts_renumbers_and_sets_diffs():
    b = BoardState.opening()
    cands = [
        candidate_from_notation(b, 1, "13/10 13/11", equity=-0.02),
        candidate_from_notation(b, 2, "8/5 6/5", equity=0.12),
        candidate_from_notation(b, 3, "24/21 13/11", equity=None),
    ]
    rank_candidates(cands)
    assert [c.move for c in cands] == ["8/5 6/5", "13/10 13/11", "24/21 13/11"]
    assert [c.rank for c in cands] == [1, 2, 3]
    assert [c.diff for c in cands] == [0.0, -0.14, None]


def test_played_equity_loss_matches_by_notation_then_board():
    b = BoardState.opening()
    cands = [candidate_from_notation(b, 1, "8/5 6/5", equity=0.1), candidate_from_notation(b, 2, "13/10 13/11", equity=0.0)]
    rank_candidates(cands)
    # Same play written differently is matched through the resulting board.
    played_board, _ = apply_move_notation(b, "13/11 13/10")
    assert played_equity_loss(cands, "13/11 13/10", played_board) == 0.1
    assert played_equity_loss(cands, "8/5 6/5", apply_move_notation(b, "8/5 6/5")[0]) == 0.0


def test_summarize_analysis_with_and_without_candidates():
    b = BoardState.opening()
    after, steps = apply_move_notation(b, "13/10 13/11")
    empty = summarize_analysis([], "xg", "13/10 13/11", after, steps)
    assert (empty.best_move, empty.equity_loss, empty.analysis_source) == (None, None, "none")
    assert [c.move for c in empty.candidates] == ["13/10 13/11"]
    assert summarize_analysis([], "xg", "x", after, fallback_to_played=False).candidates == []

    cands = [candidate_from_notation(b, 1, "13/10 13/11", equity=0.0), candidate_from_notation(b, 2, "8/5 6/5", equity=0.2)]
    full = summarize_analysis(cands, "gnubg", "13/10 13/11", after, steps)
    assert (full.best_move, full.equity_loss, full.analysis_source) == ("8/5 6/5", 0.2, "gnubg")
    assert summarize_analysis(list(cands), "xg", "13/10 13/11", after, equity_loss=0.5).equity_loss == 0.5


def test_xgid_on_roll_view_flips_turn_minus_one():
    b = BoardState.opening()
    xgid = encode_xgid(b, cube_value=2, cube_owner=1, turn=-1, dice=(3, 1), score_player=2, score_opp=4, match_length=7)
    view_board, cube_owner, sp, so = decode_xgid(xgid).on_roll_view()
    assert view_board.points == b.swap_sides().points
    assert (cube_owner, sp, so) == (-1, 4, 2)
    same = decode_xgid(encode_xgid(b, cube_owner=1, turn=1, score_player=2, score_opp=4)).on_roll_view()
    assert same[0].points == b.points and same[1:] == (1, 2, 4)
