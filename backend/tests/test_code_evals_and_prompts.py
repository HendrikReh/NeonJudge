"""Tests for deterministic Code-Based Evaluators and 4 board representation renderers."""

from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from app.engine.board import BoardState
from app.engine.xgid import decode_xgid, encode_xgid
from app.evals.code_checks import run_code_checks
from app.prompts.templates import build_checkerplay_prompt
from app.runners.omlx import call_openai_compatible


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

    # Structured Points omits raw XGID to prevent reasoning-model XGID decode loops
    p_pts = build_checkerplay_prompt(
        board=b, xgid=xgid, dice=(3, 2), match_length=5, away_player=4, away_opp=2,
        crawford=False, cube_value=1, cube_owner=0, target_move="8/5* 7/5", contrast_move="13/11 8/5*",
        candidates=cands, prompt_mode="position_only", board_rep="structured_points",
    )
    assert "XGID=" not in p_pts.user_prompt
    assert "Your Checkers (160 pips" in p_pts.user_prompt

    # Structured XGID places decoded board before Reference XGID footer
    assert p_only.user_prompt.index("Board State") < p_only.user_prompt.index("Reference XGID:")


def test_code_checks_fail_all_checks_on_empty_response():
    b = _golden_board()
    for empty in ("", "   \n\t "):
        res = run_code_checks(b, (3, 2), "8/5* 7/5", empty)
        assert res["passed"] is False
        assert res["failed_count"] == len(res["checks"])
        by_id = {c["id"]: c for c in res["checks"]}
        assert by_id["CODE_NON_EMPTY"]["passed"] is False
        assert by_id["CODE_NO_ILLEGAL_MOVE"]["passed"] is False
        assert by_id["CODE_NO_GHOST_CHECKER"]["passed"] is False
        assert by_id["CODE_TARGET_MENTIONED"]["passed"] is False
        assert by_id["CODE_PIP_MATH_OK"]["passed"] is False
        assert by_id["CODE_PIP_DIRECTION_OK"]["passed"] is False


def test_code_checks_allow_post_bar_second_die_and_skip_point_lists():
    # Bar re-entry position where bar/21* 24/23 is 100% legal on roll 4-1
    b_bar = BoardState.from_point_maps(
        you={24: 1, 13: 3, 9: 2, 8: 2, 6: 4, 4: 2},
        opp={1: 1, 12: 3, 17: 2, 19: 3, 20: 2, 21: 1, 22: 2},
        you_bar=1,
        opp_bar=1,
    )
    prose = (
        "Play bar/21* 24/23 to hit the blot inside opponent's 22/21/20/19 points "
        "rather than 4/6/8/9/13 passive structures."
    )
    res = run_code_checks(b_bar, (4, 1), "bar/21* 24/23", prose)
    assert res["passed"] is True
    assert res["failed_count"] == 0


def test_code_pip_direction_catches_pip_race_flip_without_false_positives():
    # Board where you have 145 pips and opponent has 152 pips -> you are 7 pips AHEAD (lower = ahead)
    b_ahead = BoardState.from_point_maps(
        you={13: 5, 8: 3, 6: 5, 4: 2},          # 65+24+30+8 = 127 pips
        opp={1: 2, 12: 5, 17: 3, 19: 5},       # 2*24 + 5*13 + 3*8 + 5*6 = 167 pips -> you are 40 pips AHEAD
    )
    flipped_behind = (
        "Play 13/4 to secure the anchor. Since you are 40 pips behind and facing a 40-pip deficit, "
        "you must keep contact."
    )
    res_flip = run_code_checks(b_ahead, (5, 4), "13/4", flipped_behind)
    by_id = {c["id"]: c for c in res_flip["checks"]}
    assert by_id["CODE_PIP_DIRECTION_OK"]["passed"] is False
    assert "40 pips behind" in by_id["CODE_PIP_DIRECTION_OK"]["details"]

    # Correctly stating you are ahead OR that the opponent is behind MUST PASS
    accurate = (
        "Play 13/4. You are 40 pips ahead in the race, while your opponent is 40 pips behind "
        "and has a 40-pip deficit."
    )
    res_ok = run_code_checks(b_ahead, (5, 4), "13/4", accurate)
    assert {c["id"]: c for c in res_ok["checks"]}["CODE_PIP_DIRECTION_OK"]["passed"] is True

    # Board where you are strictly BEHIND both before and after the move (185 vs 130)
    b_behind = b_ahead.swap_sides()
    flipped_ahead = "Play 24/20 13/8. You already have a 40-pip lead and are ahead in the race."
    res_flip2 = run_code_checks(b_behind, (5, 4), "24/20 13/8", flipped_ahead)
    assert {c["id"]: c for c in res_flip2["checks"]}["CODE_PIP_DIRECTION_OK"]["passed"] is False

    # Conditional phrasing ("if you were 40 pips behind") MUST NOT false-positive
    conditional = "Play 13/4. Even if you were 40 pips behind, this play stays flexible."
    res_cond = run_code_checks(b_ahead, (5, 4), "13/4", conditional)
    assert {c["id"]: c for c in res_cond["checks"]}["CODE_PIP_DIRECTION_OK"]["passed"] is True


@pytest.mark.asyncio
async def test_omlx_enable_thinking_and_http_error_detail():
    captured_bodies = []

    async def fake_post(self, url, headers=None, json=None):
        captured_bodies.append(json)
        req = httpx.Request("POST", url)
        if json["model"] == "broken-model":
            return httpx.Response(
                409,
                request=req,
                json={"error": {"message": "Model failed to load: bad weights"}},
            )
        return httpx.Response(
            200,
            request=req,
            json={
                "choices": [{"message": {"content": "Play 8/5* 7/5 to secure the 5-point."}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 12},
            },
        )

    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        # 1. oMLX with enable_thinking=False sends chat_template_kwargs
        ok = await call_openai_compatible(
            base_url="http://127.0.0.1:8000/v1",
            api_key="k",
            provider="omlx",
            model_id="Qwen4-35B-A3B-4bit",
            system_prompt="sys",
            user_prompt="usr",
            enable_thinking=False,
        )
        assert ok.error_message is None
        assert captured_bodies[-1]["chat_template_kwargs"] == {"enable_thinking": False}

        # 2. OpenAI never receives oMLX-only chat_template_kwargs
        await call_openai_compatible(
            base_url="https://api.openai.com/v1",
            api_key="k",
            provider="openai",
            model_id="gpt-4o",
            system_prompt="sys",
            user_prompt="usr",
            enable_thinking=False,
        )
        assert "chat_template_kwargs" not in captured_bodies[-1]

        # 3. Structured HTTP error message is extracted cleanly
        err = await call_openai_compatible(
            base_url="http://127.0.0.1:8000/v1",
            api_key="k",
            provider="omlx",
            model_id="broken-model",
            system_prompt="sys",
            user_prompt="usr",
        )
        assert err.error_message == "HTTP 409: Model failed to load: bad weights"


def _target_ok(board: BoardState, dice, target: str, text: str) -> bool:
    res = run_code_checks(board, dice, target, text)
    return {c["id"]: c for c in res["checks"]}["CODE_TARGET_MENTIONED"]["passed"]


def test_target_mentioned_accepts_equivalent_notations_on_real_xg_position():
    import json

    from app.engine.xgid import decode_xgid

    fixture = Path(__file__).resolve().parents[2] / "sample_data" / "stratified_xg_blunders_v2.json"
    item = next(i for i in json.loads(fixture.read_text())["items"] if i["id"] == "xg2_01")
    board = decode_xgid(item["xgid"]).board
    dice = tuple(item["dice"])
    target = item["best_move"]
    assert target == "16/10 10/6"

    for text in (
        "The best play is 16/6, bringing the back checker home safely.",
        "Play 16/10/6 here.",
        "Play 16/10 10/6 here.",
        "Play 10/6 16/10 here.",
        "Play **16/10** and **10/6** here.",
        "Play `16/10, 10/6`.",
    ):
        assert _target_ok(board, dice, target, text), text

    # Contrast-only mention must not count as addressing the target
    assert not _target_ok(board, dice, target, "I prefer 13/9 13/7 for flexibility.")


def test_target_mentioned_rejects_substring_false_positives():
    b = _golden_board()
    # Old substring check: "8/5" in "18/5*" and "7/5" in "17/5"
    assert not _target_ok(b, (3, 2), "8/5* 7/5", "Consider 18/5* 17/5 instead.")
    # Issue example: "6/1" is a substring of "16/11"
    assert not _target_ok(b, (5, 2), "13/11 6/1", "Play 16/11 and 13/11.")
    assert _target_ok(b, (5, 2), "13/11 6/1", "Play 13/11 6/1.")
    # Hit marker is optional for equivalence
    assert _target_ok(b, (3, 2), "8/5* 7/5", "Play 8/5 7/5 to make the point.")
    # Parts scattered across separate sentences do not count as naming the play
    assert not _target_ok(
        b, (3, 2), "8/5* 7/5", "Hitting with 8/5* is tempting. Later, 7/5 might also help."
    )


def test_target_mentioned_handles_doubles_shorthand():
    b = _golden_board()
    for text in ("Play 13/7(2).", "Play 13/7 13/7.", "Play 13/10(2) 10/7(2).", "Play 13/10/7(2)."):
        assert _target_ok(b, (3, 3), "13/7(2)", text), text
    assert not _target_ok(b, (3, 3), "13/7(2)", "Play 13/7 only once.")


def _illegal_tokens(res: dict) -> list:
    by_id = {c["id"]: c for c in res["checks"]}
    return [e["token"] for cid in ("CODE_NO_ILLEGAL_MOVE", "CODE_NO_GHOST_CHECKER") for e in by_id[cid]["offending_tokens"]]


def test_opponent_moves_are_not_flagged_as_player_errors():
    b = _golden_board()
    # Opponent's 10/4 in their numbering (our 15 -> 21): a ghost move from our side.
    text = "Play 8/5* 7/5. After that the opponent might play 10/4 to tidy up his board."
    assert _illegal_tokens(run_code_checks(b, (3, 2), "8/5* 7/5", text)) == []
    # Opponent move written in our numbering: he has checkers on our 21-point.
    ours = "Play 8/5* 7/5. That midpoint is one he can attack with 21/17."
    assert _illegal_tokens(run_code_checks(b, (3, 2), "8/5* 7/5", ours)) == []
    # Same move attributed to the player is still flagged.
    own = "Play 8/5* 7/5. You could also play 10/4 to tidy up."
    assert "10/4" in _illegal_tokens(run_code_checks(b, (3, 2), "8/5* 7/5", own))
    # "his" is a possessive, not the mover.
    possessive = "Play 8/5* 7/5. Hitting his blot with 10/4 also works."
    assert "10/4" in _illegal_tokens(run_code_checks(b, (3, 2), "8/5* 7/5", possessive))
    # Implausible for the opponent in both numberings: still flagged.
    bad = "Play 8/5* 7/5. Then he can play 20/12."
    assert _illegal_tokens(run_code_checks(b, (3, 2), "8/5* 7/5", bad)) == ["20/12"]


def test_moves_for_a_different_roll_are_checked_against_that_roll():
    b = _golden_board()
    # 8/5* 8/6 empties our 8-point, so 8/2 only works on the pre-move board with a 6.
    hypo = "Play 8/5* 8/6. With a 6-1 you would play 8/2 6/5 instead."
    assert _illegal_tokens(run_code_checks(b, (3, 2), "8/5* 8/6", hypo)) == []
    no_roll = "Play 8/5* 8/6. Later you could play 8/2."
    assert "8/2" in _illegal_tokens(run_code_checks(b, (3, 2), "8/5* 8/6", no_roll))
    # A range such as "points 3-6" is not a roll.
    rng = "Play 8/5* 8/6. Your points 3-6 matter, so 8/2 is wrong."
    assert "8/2" in _illegal_tokens(run_code_checks(b, (3, 2), "8/5* 8/6", rng))
    # A ghost checker stays illegal on any roll.
    ghost = "Play 8/5* 7/5. With a 6-1 you would play 9/3."
    assert "9/3" in _illegal_tokens(run_code_checks(b, (3, 2), "8/5* 7/5", ghost))


def test_moves_legal_only_after_the_target_need_a_later_turn_or_this_roll():
    """NeonJudge-xn1.19: the after-board fallback no longer accepts player moves of any distance."""
    b = _golden_board()
    # 13/7 is legal after 8/5* 7/5 but six pips cannot be made with this 3-2.
    wrong = "Play 8/5* 7/5, or 13/7 instead."
    assert "13/7" in _illegal_tokens(run_code_checks(b, (3, 2), "8/5* 7/5", wrong))
    # The same move as a plan for a later turn or a hypothetical roll is not an error of this roll.
    for plan in (
        "Play 8/5* 7/5. Next turn you can bring 13/7 down.",
        "Play 8/5* 7/5. A 6 gives you 13/7 to cover.",
        "Play 8/5* 7/5, and 13/7 becomes a builder.",
    ):
        assert _illegal_tokens(run_code_checks(b, (3, 2), "8/5* 7/5", plan)) == [], plan
    # Continuing from a point the target play landed on, by a distance this roll can make.
    assert _illegal_tokens(run_code_checks(b, (3, 2), "8/5* 7/5", "Play 8/5* 7/5, then 5/3.")) == []
    # ... but not by a distance it cannot make.
    assert "5/1" in _illegal_tokens(run_code_checks(b, (3, 2), "8/5* 7/5", "Play 8/5* 7/5, then 5/1."))


def test_code_pip_math_accepts_contrast_move_after_pips():
    """NeonJudge-jvg: exact post-contrast pip counts/diffs must not false-fail CODE_PIP_MATH_OK."""
    b = decode_xgid("XGID=-BBaCBD-----------a----bdA:1:-1:1:32:4:10:0:13:8").board
    # Before: you=77, opp=37 (diff 40).
    # Target bar/22 5/3* hits on 3 -> you=72, opp=40 (diff 32).
    # Contrast bar/22 6/4 does not hit -> you=72, opp=37 (diff 35).
    text = (
        "Play bar/22 5/3* rather than bar/22 6/4. "
        "Quietly playing bar/22 6/4 leaves you 35 pips behind with no counterplay."
    )
    without_contrast = run_code_checks(b, (3, 2), "bar/22 5/3*", text)
    pip_without = next(c for c in without_contrast["checks"] if c["id"] == "CODE_PIP_MATH_OK")
    assert not pip_without["passed"]
    assert 35 in pip_without["offending_tokens"]

    with_contrast = run_code_checks(b, (3, 2), "bar/22 5/3*", text, contrast_move="bar/22 6/4")
    pip_with = next(c for c in with_contrast["checks"] if c["id"] == "CODE_PIP_MATH_OK")
    assert pip_with["passed"]
    assert with_contrast["passed"]


def test_markdown_escaped_hit_asterisk_and_home_board_6_6_fraction():
    """NeonJudge-2th: **6/2\\* 2/1** satisfies CODE_TARGET_MENTIONED and '6/6 home board' is not an illegal move."""
    # Item #63 board: 6/2* 2/1 on roll 4-1
    b_hit = decode_xgid("XGID=-Aa--BDBB---dBB--a-cbb-b--:0:0:1:41:4:11:0:13:8").board
    res_hit = run_code_checks(
        b_hit,
        (4, 1),
        "6/2* 2/1",
        "**6/2\\* 2/1** is the best play because it hits and makes the 1-point, leaving **14/13 14/10** behind.",
        contrast_move="14/13 14/10",
    )
    by_id = {c["id"]: c for c in res_hit["checks"]}
    assert by_id["CODE_TARGET_MENTIONED"]["passed"]
    assert res_hit["passed"]

    # Item #67 board: 19/16 7/6 on roll 3-1 with a 6/6 home board mention
    b_hb = decode_xgid("XGID=-BBBBBBA----b------Bcabdc-:1:1:1:31:1:5:0:13:8").board
    res_hb = run_code_checks(
        b_hb,
        (3, 1),
        "19/16 7/6",
        "`19/16 7/6` beats `7/4 4/3`: your own 6/6 home board answers incoming shots.",
        contrast_move="7/4 4/3",
    )
    assert res_hb["passed"]

    # Genuine backwards moves like 7/9 remain illegal
    res_back = run_code_checks(
        b_hb,
        (3, 1),
        "19/16 7/6",
        "`19/16 7/6` beats the 7/9 line.",
        contrast_move="7/4 4/3",
    )
    assert "7/9" in _illegal_tokens(res_back)


def test_session6_tnr_false_positive_guards():
    """NeonJudge-b1w: eliminate the 6 Session #6 code-check false positives without loosening real errors."""
    # 1. Future-roll bullet examples ("- 5-2 plays 4/off 4/2")
    b3 = decode_xgid("XGID=bDBCCa-b---------cbe------:1:-1:1:31:4:0:0:13:8").board
    res3 = run_code_checks(
        b3,
        (3, 1),
        "4/1 3/2",
        "Play 4/1 3/2 over 4/1 1/off. Follow-up rolls:\n- 5-2 plays 4/off 4/2.\n- 2-1 plays 4/2 4/3.",
        contrast_move="4/1 1/off",
    )
    assert res3["passed"], res3

    # 2. Adjacent point-pair prose ("from 22/21 to 21/20", "12/11 checkers")
    b4 = decode_xgid("XGID=b-B---CbDA--ABa--cbe-AA---:1:-1:1:32:4:0:0:13:8").board
    res4 = run_code_checks(
        b4,
        (3, 2),
        "22/20 12/9",
        "Play 22/20 12/9. Moving from 22/21 to 21/20 gives adjacent blots; leaving checkers on 22/21 is weaker.",
        contrast_move="13/11 13/10",
    )
    assert res4["passed"], res4

    b18 = decode_xgid("XGID=---A--E-C--bdB--AabbbbB-A-:0:0:1:61:0:8:0:13:8").board
    res18 = run_code_checks(
        b18,
        (6, 1),
        "22/16 6/5",
        "Play 22/16 6/5 to build a blockade against those 12/11 checkers.",
        contrast_move="16/10 6/5",
    )
    assert res18["passed"], res18

    # 3. Plural die-number continuation ("absorb 3s, 2s (3/1)")
    b9 = decode_xgid("XGID=aBbDCCC-----b--b---bbbb---:3:-1:1:53:1:1:0:13:8").board
    res9 = run_code_checks(
        b9,
        (5, 3),
        "6/3 5/off",
        "Play 6/3 5/off. From the 3-pt it can absorb 3s, 2s (3/1) and small numbers.",
        contrast_move="6/1 3/off",
    )
    assert res9["passed"], res9

    # 4. Accurately noting blocked moves ("24/21 is blocked, and 24/22 and 24/19 are blocked")
    b11 = decode_xgid("XGID=-b--B-D-B---eE---a-c-bb-B-:0:0:1:33:1:1:0:13:8").board
    res11 = run_code_checks(
        b11,
        (3, 3),
        "8/5 8/5 6/3 6/3",
        "Play 8/5(2) 6/3(2). Your 3s from the back are dead: 24/21 is blocked, and 24/22 and 24/19 are blocked.",
        contrast_move="13/10 13/10 10/7 10/7",
    )
    assert res11["passed"], res11
    # Saying an actually-empty/ghost move is blocked is NOT exempted
    res11_ghost = run_code_checks(
        b11,
        (3, 3),
        "8/5 8/5 6/3 6/3",
        "Play 8/5(2) 6/3(2). Note 9/6 is blocked.",
    )
    assert not res11_ghost["passed"]

    # 5. Single-checker hit penalty ("costs you 24 pips" on a 1-pt blot)
    b16 = decode_xgid("XGID=-abBBBB-AAA-bC--Ababda----:1:-1:1:63:6:6:0:13:8").board
    res16 = run_code_checks(
        b16,
        (6, 3),
        "13/7 10/7",
        "Play 13/7 10/7 instead of 10/4 4/1*. Any 1 hits the 1-pt blot. That costs you 24 pips.",
        contrast_move="10/4 4/1*",
    )
    assert res16["passed"], res16
    # Arbitrary bad total pip count still fails
    res16_bad = run_code_checks(
        b16,
        (6, 3),
        "13/7 10/7",
        "Play 13/7 10/7. Your total pip count is 199 pips.",
        contrast_move="10/4 4/1*",
    )
    assert not res16_bad["passed"]


def test_plural_die_numbers_do_not_exempt_wrong_roll_moves():
    """NeonJudge-6tb (#44): a plural die number only exempts the step it labels, at that die's distance."""
    b = decode_xgid("XGID=-b----E-C---eE---c-e----B-:0:0:1:32:0:0:0:7:10").board

    def illegal(text: str) -> list:
        return _illegal_tokens(run_code_checks(b, (3, 2), "13/10 13/11", "Play 13/10 13/11. " + text))

    # Plural die numbers that describe shots, not the move: 13/7 and 13/4 are not plays of a 3-2.
    assert "13/7" in illegal("Playing 13/7 leaves only 6s to hit.")
    assert "13/4" in illegal("13/4 is also fine and avoids 5s and 6s.")
    assert "13/7" in illegal("Only 6s hit, so 13/7 fails.")
    # A die label must match the step's distance (13/9 is a 4, not a 6).
    assert "13/9" in illegal("It absorbs 6s (13/9).")
    # A die label right before the step it describes is a later-turn continuation.
    assert illegal("It absorbs 6s (13/7) and 4s (13/9).") == []
    assert illegal("6s: 13/7.") == []
    assert illegal("They play 6s safely (13/7).") == []
    assert illegal("From 13:\n- **6s run to the bar point** with 13/7.") == []
    assert "13/7" in illegal("6s run on, and 13/7 follows.")

    # Pos 9A: "absorb 3s, 2s (3/1)" stays exempt.
    b9 = decode_xgid("XGID=aBbDCCC-----b--b---bbbb---:3:-1:1:53:1:1:0:13:8").board
    res9 = run_code_checks(
        b9,
        (5, 3),
        "6/3 5/off",
        "Play 6/3 5/off. From the 3-pt it can absorb 3s, 2s (3/1) and small numbers.",
        contrast_move="6/1 3/off",
    )
    assert res9["passed"], res9


# Demo positions of the v0.4.0 oMLX smoke run (NeonJudge-dxw).
_DXW_32 = BoardState(points=[0, -1, 0, 0, 0, -1, 5, 2, 2, 0, 0, 0, -4, 4, 0, -1, 0, -2, 0, -4, 0, -2, 0, 0, 2, 0])
_DXW_61 = BoardState(points=[0, -1, 0, 0, 0, -1, 5, 0, 3, 0, 0, 0, -4, 5, 0, -1, 0, -3, 0, -5, 0, 0, 0, 0, 2, 0])
_DXW_54 = BoardState(points=[0, -2, 0, 0, 2, 0, 4, 0, 3, 0, 0, 1, -3, 3, -1, 0, 0, -3, 0, -4, 2, -2, 0, 0, 0, 0])


def _failed(res: dict) -> dict:
    return {c["id"]: c["offending_tokens"] for c in res["checks"] if not c["passed"]}


def test_hyphen_notation_is_not_read_across_the_slash():
    """"12-10/13-11" is two moves in hyphen notation, not the move 10/13."""
    def failed(text: str) -> dict:
        return _failed(run_code_checks(_DXW_32, (3, 2), "8/5* 7/5", "Play 8/5* 7/5. " + text))

    for hyphen in ("-", "\u2010", "\u2011", "\u2013"):
        assert failed(f"He can attack with 12{hyphen}10/13{hyphen}11 or 15{hyphen}13 hits.") == {}
    # Slash moves joined by hyphens, or with a hyphen on one side only, are still checked.
    for text in ("Then 13/11-10/13-8/6 follows.", "It is 3-10/13 now.", "Next to 10/13-4."):
        assert [t["token"] for t in failed(text)["CODE_NO_ILLEGAL_MOVE"]] == ["10/13"], text


def test_pip_distance_of_a_checker_on_a_named_point():
    """A single checker's distance is compared with the checker on that point, not with the race totals."""
    def bad_pips(text: str) -> list:
        return _failed(run_code_checks(_DXW_61, (6, 1), "13/7 8/7", "Play 13/7 8/7. " + text)).get("CODE_PIP_MATH_OK", [])

    assert bad_pips("A man on the 24\u2011point is a man that has to travel 24 pips home.") == []
    assert bad_pips("The blot on your 1-point had **24 pips** to travel.") == []
    assert bad_pips("His checker on your 5-point is 20 pips from home.") == []
    # Wrong distance, no such checker, or not a distance at all.
    assert bad_pips("A man on the 24-point has to travel 22 pips home.") == [22]
    assert bad_pips("A man on the 22-point has to travel 22 pips home.") == [22]
    assert bad_pips("Hitting on the 1-point gains 24 pips.") == [24]
    assert bad_pips("With the 24-point anchor you trail by 24 pips.") == [24]
    # A checker sent back, with "costing" and bold text.
    assert bad_pips("That sends your checker back to the bar, costing you **24 pips**.") == []
    assert bad_pips("That sends your checker back to the bar, costing you **44 pips**.") == [44]


def test_moves_for_next_turn_numbers():
    """"your next 6s: 8/2" is a plan for a later turn; it must still be legal after the target play."""
    def failed(text: str) -> dict:
        return _failed(run_code_checks(_DXW_54, (5, 4), "13/8 11/7", "Play 13/8 11/7. " + text))

    assert failed("Play to make the 7-point (your next 7s and 6s: 8/2).") == {}
    # 7/1 is blocked after the target play: an illegal move, but the checker on 7 is not a ghost.
    blocked = failed("Your next 7s and 6s: 7/1, 8/2.")
    assert list(blocked) == ["CODE_NO_ILLEGAL_MOVE"]
    assert [t["token"] for t in blocked["CODE_NO_ILLEGAL_MOVE"]] == ["7/1"]
    assert "Blocked" in blocked["CODE_NO_ILLEGAL_MOVE"][0]["reason"]
    # A real ghost checker stays one, and this roll's moves are still checked against this roll.
    assert "CODE_NO_GHOST_CHECKER" in failed("Your next 6s: 9/3.")
    assert "CODE_NO_ILLEGAL_MOVE" in failed("8/2 is also possible now.")
