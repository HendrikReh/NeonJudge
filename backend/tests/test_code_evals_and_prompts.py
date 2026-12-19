"""Tests for deterministic Code-Based Evaluators and 4 board representation renderers."""

from pathlib import Path

from app.engine.board import BoardState
from app.engine.xgid import encode_xgid
from app.evals.code_checks import run_code_checks
from app.prompts.templates import build_checkerplay_prompt


def _golden_board() -> BoardState:
    return BoardState.from_point_maps(
        you={24: 2, 13: 4, 8: 2, 7: 2, 6: 5},
        opp={1: 1, 5: 1, 12: 4, 15: 1, 17: 2, 19: 4, 21: 2},
    )


def test_code_checks_catch_illegal_move_ghost_checker_and_bad_pips():
    b = _golden_board()
    bad_text = (
        "You should consider 24/21 or moving from 9/6 instead of 8/5* 7/5. "
        "Your pip count is 199 pips."
    )
    res = run_code_checks(b, (3, 2), "8/5* 7/5", bad_text)
    assert res["passed"] is False
    by_id = {c["id"]: c for c in res["checks"]}
    assert by_id["CODE_NO_ILLEGAL_MOVE"]["passed"] is False
    assert by_id["CODE_NO_GHOST_CHECKER"]["passed"] is False
    assert by_id["CODE_PIP_MATH_OK"]["passed"] is False
    assert by_id["CODE_TARGET_MENTIONED"]["passed"] is True

    good_text = (
        "Play 8/5* 7/5 to secure the 5-point. Your pip count drops from 160 pips to 155 pips "
        "and beats 13/11 8/5* despite 15/36 indirect shots."
    )
    res_ok = run_code_checks(b, (3, 2), "8/5* 7/5", good_text)
    assert res_ok["passed"] is True
    assert res_ok["failed_count"] == 0


def test_prompt_isolation_and_all_four_representations(tmp_path: Path):
    b = _golden_board()
    xgid = encode_xgid(b, dice=(3, 2), score_player=1, score_opp=3, match_length=5)
    cands = [
        {"rank": 1, "move": "8/5* 7/5", "equity": 0.512, "diff": 0.0, "win_pct": 62.4, "gammon_pct": 24.1, "bg_pct": 1.4},
        {"rank": 2, "move": "13/11 8/5*", "equity": 0.464, "diff": -0.048, "win_pct": 60.9, "gammon_pct": 22.8, "bg_pct": 1.2},
    ]

    # Position-Only must NEVER leak engine equity numbers
    p_only = build_checkerplay_prompt(
        board=b, xgid=xgid, dice=(3, 2), match_length=5, away_player=4, away_opp=2,
        crawford=False, cube_value=1, cube_owner=0, target_move="8/5* 7/5", contrast_move="13/11 8/5*",
        candidates=cands, prompt_mode="position_only", board_rep="structured_xgid",
    )
    assert "+0.512" not in p_only.user_prompt
    assert "Engine Analysis" not in p_only.user_prompt

    # Engine-Grounded must include equities
    p_eng = build_checkerplay_prompt(
        board=b, xgid=xgid, dice=(3, 2), match_length=5, away_player=4, away_opp=2,
        crawford=False, cube_value=1, cube_owner=0, target_move="8/5* 7/5", contrast_move="13/11 8/5*",
        candidates=cands, prompt_mode="engine_grounded", board_rep="ascii_board",
    )
    assert "+0.512" in p_eng.user_prompt
    assert "|BAR|" in p_eng.user_prompt

    # Before+After diff
    p_diff = build_checkerplay_prompt(
        board=b, xgid=xgid, dice=(3, 2), match_length=5, away_player=4, away_opp=2,
        crawford=False, cube_value=1, cube_owner=0, target_move="8/5* 7/5", contrast_move="13/11 8/5*",
        candidates=cands, prompt_mode="position_only", board_rep="before_after_diff",
    )
    assert "AFTER 8/5* 7/5" in p_diff.user_prompt

    # Vision PNG renders an actual PNG image
    p_vis = build_checkerplay_prompt(
        board=b, xgid=xgid, dice=(3, 2), match_length=5, away_player=4, away_opp=2,
        crawford=False, cube_value=1, cube_owner=0, target_move="8/5* 7/5", contrast_move="13/11 8/5*",
        candidates=cands, prompt_mode="position_only", board_rep="vision_png", renders_dir=tmp_path,
    )
    assert p_vis.image_path is not None
    assert Path(p_vis.image_path).exists()
    assert Path(p_vis.image_path).stat().st_size > 1000
