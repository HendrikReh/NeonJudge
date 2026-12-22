"""CI-independent unit tests for the GNU Backgammon CLI (`gnubg -t`) adapter.

Uses real stdout samples captured from GNU Backgammon 1.08.003 so tests verify
exact parsing, XGID canonicalization, error handling, and legal-board parity
without requiring a local `gnubg` binary in CI.
"""

from __future__ import annotations

import json
import math
import subprocess
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.database import Base, get_db
from app.db.models import Match, Position
from app.engine.board import BoardState
from app.engine.gnubg_cli import (
    analyze_position_with_gnubg,
    normalize_xgid_for_gnubg,
    parse_gnubg_hint_output,
)
from app.engine.moves import generate_legal_moves
from app.engine.xgid import decode_xgid, encode_xgid
from app.main import app


OPENING_43_PLY2_STDOUT = """\
GNU Backgammon 1.08.003 20261117

Copyright (C) 1999-2004 Gary Wong.
`eval' and `hint' chequerplay will use 2 ply evaluation.
 GNU Backgammon  Position ID: 4HPwATDgc/ABMA
                 Match ID   : cAkOAAAAAAAE

    1. Cubeful 2-ply    13/10 13/9                   Eq.: +0.006
       0.496 0.155 0.009 - 0.504 0.141 0.008
        2-ply cubeful prune [world class]
    2. Cubeful 2-ply    24/21 13/9                   Eq.: +0.005 (-0.000)
       0.499 0.140 0.007 - 0.501 0.133 0.006
        2-ply cubeful prune [world class]
    3. Cubeful 2-ply    24/20 13/10                  Eq.: +0.004 (-0.002)
       0.500 0.136 0.006 - 0.500 0.132 0.006
        2-ply cubeful prune [world class]
"""

BEAROFF_DOUBLES_55_STDOUT = """\
    1. Cubeful 2-ply    6/1 5/off(3)                 Eq.: +1.000
       0.972 0.000 0.000 - 0.028 0.000 0.000
        2-ply cubeful prune [world class]
    2. Cubeful 2-ply    6/1(2) 5/off(2)              Eq.: +0.994 (-0.006)
       0.956 0.000 0.000 - 0.044 0.000 0.000
        2-ply cubeful prune [world class]
"""

CHAINED_HIT_DOUBLES_22_STDOUT = """\
    1. Cubeful 0-ply    24/22*/20* 6/4(2)            Eq.: +0.517
       0.616 0.217 0.005 - 0.384 0.073 0.002
        0-ply cubeful prune [expert]
    2. Cubeful 0-ply    24/22*/20*(2)                Eq.: +0.323 (-0.194)
       0.570 0.160 0.005 - 0.430 0.066 0.002
        0-ply cubeful prune [expert]
"""

FORCED_BAR_ENTRY_STDOUT = """\
    1. Cubeful 0-ply    bar/18                       Eq.: -1.000
       0.190 0.070 0.007 - 0.810 0.147 0.000
        0-ply cubeful prune [expert]
"""

MIXED_PLY_AND_CUBELESS_STDOUT = """\
    1. Cubeful 2-ply    6/3 5/off                    Eq.: +0.533
       0.648 0.000 0.000 - 0.352 0.000 0.000
        2-ply cubeful prune [world class]
    2. Cubeless 2-ply   5/off 4/1                    Eq.: +0.451 (-0.082)
       62.5% 0.0% 0.0% - 37.5% 0.0% 0.0%
    3. Cubeful 0-ply    6/1 5/2                      Eq.: +0.098 (-0.435)
       50.5 0.0 0.0 - 49.5 0.0 0.0
"""

DANCING_STDOUT = """\
GNU Backgammon 1.08.003 20261117
There are no legal moves.
"""


# `hint` answers with a cube analysis instead of a move list when no dice are set
CUBE_ANALYSIS_STDOUT = """\
Cube analysis
2-ply cubeless equity +0.076
  0.525 0.149 0.007 - 0.475 0.125 0.005
Cubeful equities:
1. No double           +0.105
2. Double, pass        +1.000  (+0.895)
3. Double, take        -0.171  (-0.276)
Proper cube action: No double, take (23.6%)
"""


def _assert_not_negative_zero(val: float) -> None:
    if val == 0.0:
        assert math.copysign(1.0, val) > 0


def test_parse_real_opening_43_normalizes_negative_zero():
    board = BoardState.opening()
    cands = parse_gnubg_hint_output(OPENING_43_PLY2_STDOUT, board, (4, 3), max_candidates=5)
    assert len(cands) == 3
    assert cands[0]["move"] == "13/10 13/9"
    assert cands[0]["equity"] == 0.006
    assert cands[0]["diff"] == 0.0
    assert cands[0]["win_pct"] == 49.6
    assert cands[0]["gammon_pct"] == 15.5
    assert cands[0]["bg_pct"] == 0.9

    # Real gnubg prints (-0.000) for near-ties; ensure it becomes +0.0, not -0.0
    assert cands[1]["move"] == "24/21 13/9"
    assert cands[1]["diff"] == 0.0
    _assert_not_negative_zero(cands[1]["diff"])

    legal_boards = {tuple(b.points) for _, b in generate_legal_moves(board, (4, 3))}
    for c in cands:
        assert tuple(c["resulting_board"]["points"]) in legal_boards


def test_parse_bearoff_doubles_and_chained_hit_repeats():
    b_bear = BoardState.from_point_maps(
        you={6: 2, 5: 3, 4: 2, 2: 2},
        opp={20: 3, 21: 3, 22: 3, 23: 2},
    )
    bear_cands = parse_gnubg_hint_output(BEAROFF_DOUBLES_55_STDOUT, b_bear, (5, 5), max_candidates=5)
    assert [c["move"] for c in bear_cands] == ["6/1 5/off(3)", "6/1(2) 5/off(2)"]
    assert bear_cands[0]["win_pct"] == 97.2
    assert bear_cands[1]["diff"] == -0.006
    legal_bear = {tuple(b.points) for _, b in generate_legal_moves(b_bear, (5, 5))}
    for c in bear_cands:
        assert tuple(c["resulting_board"]["points"]) in legal_bear

    b_chain = BoardState.from_point_maps(
        you={24: 2, 13: 5, 8: 3, 6: 5},
        opp={22: 1, 20: 1, 12: 5, 17: 3, 19: 5},
    )
    chain_cands = parse_gnubg_hint_output(CHAINED_HIT_DOUBLES_22_STDOUT, b_chain, (2, 2), max_candidates=5)
    assert len(chain_cands) == 2
    # Both moves hit both opponent blots on 22 and 20
    assert chain_cands[0]["resulting_board"]["opp_bar"] == 2
    assert chain_cands[1]["resulting_board"]["opp_bar"] == 2
    assert chain_cands[1]["resulting_board"]["points"][20] == 2
    legal_chain = {tuple(b.points) for _, b in generate_legal_moves(b_chain, (2, 2))}
    for c in chain_cands:
        assert tuple(c["resulting_board"]["points"]) in legal_chain


def test_parse_forced_bar_entry_mixed_formats_and_dancing():
    b_bar = BoardState.from_point_maps(
        you={6: 14},
        opp={19: 2, 20: 2, 21: 2, 22: 2, 23: 2, 1: 5},
        you_bar=1,
    )
    bar_cands = parse_gnubg_hint_output(FORCED_BAR_ENTRY_STDOUT, b_bar, (6, 1), max_candidates=5)
    assert len(bar_cands) == 1
    assert bar_cands[0]["move"] == "bar/18"
    assert bar_cands[0]["resulting_board"]["you_bar"] == 0
    assert bar_cands[0]["resulting_board"]["points"][18] == 1

    b_two = BoardState.from_point_maps(
        you={6: 1, 5: 1, 4: 2, 2: 1},
        opp={19: 1, 20: 2, 22: 1, 24: 1},
    )
    mixed = parse_gnubg_hint_output(MIXED_PLY_AND_CUBELESS_STDOUT, b_two, (5, 3), max_candidates=5)
    assert len(mixed) == 3
    assert [c["win_pct"] for c in mixed] == [64.8, 62.5, 50.5]

    b_dance = BoardState.from_point_maps(
        you={6: 14},
        opp={19: 2, 20: 2, 21: 2, 22: 2, 23: 2, 24: 2, 1: 3},
        you_bar=1,
    )
    dance = parse_gnubg_hint_output(DANCING_STDOUT, b_dance, (6, 1), max_candidates=5)
    assert len(dance) == 1
    assert dance[0]["move"] == "Cannot move"
    assert dance[0]["equity"] is None
    assert dance[0]["resulting_board"]["points"] == b_dance.points


@pytest.mark.parametrize(
    ("stdout", "detail"),
    [
        ("", "the output was empty"),
        ("GNU Backgammon 1.08.003\n1. 13/10 13/9 equity 0.006\n\n", "1. 13/10 13/9 equity 0.006"),
        (CUBE_ANALYSIS_STDOUT, "Proper cube action"),
    ],
)
def test_parse_unreadable_output_raises_instead_of_inventing_moves(stdout, detail):
    with pytest.raises(RuntimeError, match="Could not read any moves") as exc_info:
        parse_gnubg_hint_output(stdout, BoardState.opening(), (4, 3))
    assert detail in str(exc_info.value)


def test_normalize_xgid_for_gnubg_handles_turn_dice_and_prefix():
    b_hit = BoardState.from_point_maps(
        you={24: 2, 13: 4, 8: 2, 7: 2, 6: 5},
        opp={1: 1, 5: 1, 12: 4, 15: 1, 17: 2, 19: 4, 21: 2},
    )
    # 1. Missing XGID= prefix and dice=00 in XGID
    raw_no_prefix = encode_xgid(
        b_hit, cube_value=2, cube_owner=1, turn=1, dice=(0, 0), score_player=2, score_opp=3, match_length=7
    ).removeprefix("XGID=")
    norm = normalize_xgid_for_gnubg(raw_no_prefix, b_hit, (3, 2))
    assert norm.startswith("XGID=")
    xp = decode_xgid(norm)
    assert xp.turn == 1
    assert xp.dice == (3, 2)
    assert xp.cube_owner == 1
    assert (xp.score_player, xp.score_opp) == (2, 3)

    # 2. Unflipped XGID with turn=-1 while `board` is already in player-on-roll orientation
    swapped_xgid = encode_xgid(
        b_hit.swap_sides(),
        cube_value=2,
        cube_owner=-1,
        turn=-1,
        dice=(3, 2),
        score_player=3,
        score_opp=2,
        match_length=7,
    )
    norm_swapped = normalize_xgid_for_gnubg(swapped_xgid, b_hit, (3, 2))
    xp_swapped = decode_xgid(norm_swapped)
    assert xp_swapped.turn == 1
    assert xp_swapped.board.points == b_hit.points
    assert xp_swapped.cube_owner == 1
    assert (xp_swapped.score_player, xp_swapped.score_opp) == (2, 3)

    # 3. Malformed XGID raises RuntimeError
    with pytest.raises(RuntimeError, match="Invalid XGID"):
        normalize_xgid_for_gnubg("XGID=invalid:foo", b_hit, (3, 2))


def test_analyze_position_with_gnubg_flags_and_error_handling():
    board = BoardState.opening()
    xgid = encode_xgid(board, dice=(4, 3))

    # Happy path verifies `-r` and deterministic `set output` commands
    fake_ok = subprocess.CompletedProcess(
        args=["gnubg", "-t", "-q", "-r"],
        returncode=0,
        stdout=OPENING_43_PLY2_STDOUT,
        stderr="",
    )
    with patch("app.engine.gnubg_cli.is_gnubg_available", return_value=True), patch(
        "app.engine.gnubg_cli.subprocess.run", return_value=fake_ok
    ) as mock_run:
        cands = analyze_position_with_gnubg(xgid, board, (4, 3), ply=2, max_candidates=3)
        assert len(cands) == 3
        cmd_args = mock_run.call_args.args[0]
        assert "-r" in cmd_args and "-t" in cmd_args and "-q" in cmd_args
        stdin_text = mock_run.call_args.kwargs["input"]
        assert "set output mwc off" in stdin_text
        assert "set output winpc off" in stdin_text
        assert "set output digits 3" in stdin_text

    # Non-zero exit MUST raise even when copyright banner is printed to stdout
    fake_crash = subprocess.CompletedProcess(
        args=["gnubg", "-t", "-q", "-r"],
        returncode=1,
        stdout="GNU Backgammon 1.08.003\nCopyright (C) 1999-2004 Gary Wong.\n",
        stderr="GNU Backgammon couldn't find a weights file.",
    )
    with patch("app.engine.gnubg_cli.is_gnubg_available", return_value=True), patch(
        "app.engine.gnubg_cli.subprocess.run", return_value=fake_crash
    ):
        with pytest.raises(RuntimeError, match="exit 1"):
            analyze_position_with_gnubg(xgid, board, (4, 3), ply=2)

    # Zero exit with stderr XGID error MUST raise
    fake_bad_xgid = subprocess.CompletedProcess(
        args=["gnubg", "-t", "-q", "-r"],
        returncode=0,
        stdout="You must set up a board first.\n",
        stderr="Not a valid XGID '...'",
    )
    with patch("app.engine.gnubg_cli.is_gnubg_available", return_value=True), patch(
        "app.engine.gnubg_cli.subprocess.run", return_value=fake_bad_xgid
    ):
        with pytest.raises(RuntimeError, match="Not a valid XGID"):
            analyze_position_with_gnubg(xgid, board, (4, 3), ply=2)

    # Timeout raises RuntimeError
    with patch("app.engine.gnubg_cli.is_gnubg_available", return_value=True), patch(
        "app.engine.gnubg_cli.subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="gnubg", timeout=60)
    ):
        with pytest.raises(RuntimeError, match="timed out"):
            analyze_position_with_gnubg(xgid, board, (4, 3), ply=3)

    # Missing binary raises RuntimeError
    with patch("app.engine.gnubg_cli.is_gnubg_available", return_value=False):
        with pytest.raises(RuntimeError, match="not installed on PATH"):
            analyze_position_with_gnubg(xgid, board, (4, 3), ply=2)


def test_analyze_gnubg_endpoint_matches_equivalent_move_notation(tmp_path):
    """Recorded move notation like `6/1 6/1 5/off 5/off` matches gnubg's `6/1(2) 5/off(2)` via board parity."""
    b_bear = BoardState.from_point_maps(
        you={6: 2, 5: 3, 4: 2, 2: 2},
        opp={20: 3, 21: 3, 22: 3, 23: 2},
    )
    xgid = encode_xgid(b_bear, dice=(5, 5))
    fake_candidates = parse_gnubg_hint_output(BEAROFF_DOUBLES_55_STDOUT, b_bear, (5, 5))

    db_file = tmp_path / "test_gnubg_api.db"
    eng = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=eng)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    payload = json.dumps({
        "player_a": "Alice",
        "player_b": "Bob",
        "match_length": 0,
        "positions": [
            {
                "xgid": xgid,
                "dice": [5, 5],
                "recorded_move": "6/1 6/1 5/off 5/off",
                "candidates": [],
            }
        ],
    }).encode("utf-8")

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            up = client.post(
                "/api/matches/import",
                files={"file": ("bearoff.xg", payload, "application/octet-stream")},
            )
            assert up.status_code == 200
            match_id = up.json()["id"]

            pos_res = client.get(f"/api/matches/{match_id}/positions")
            assert pos_res.status_code == 200
            pos_id = pos_res.json()[0]["id"]

            with patch("app.routers.matches.analyze_position_with_gnubg", return_value=fake_candidates):
                res = client.post(f"/api/matches/positions/{pos_id}/analyze-gnubg?ply=2")
                assert res.status_code == 200
                body = res.json()
                assert body["analysis_source"] == "gnubg_2ply"
                assert body["best_move"] == "6/1 5/off(3)"
                assert body["equity_loss"] == 0.006
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_analyze_gnubg_endpoint_keeps_stored_analysis_when_output_is_unreadable(tmp_path):
    """Unreadable gnubg output answers 503 and leaves the earlier analysis alone; dancing is still stored."""
    b_dance = BoardState.from_point_maps(
        you={6: 14},
        opp={19: 2, 20: 2, 21: 2, 22: 2, 23: 2, 24: 2, 1: 3},
        you_bar=1,
    )
    eng = create_engine(f"sqlite:///{tmp_path / 'test_gnubg_unreadable.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=eng)

    def make_position(board: BoardState, dice: tuple[int, int], **analysis) -> Position:
        return Position(
            xgid=encode_xgid(board, dice=dice),
            board_json=json.dumps(board.to_dict()),
            dice=f"{dice[0]}-{dice[1]}",
            **analysis,
        )

    xg_analysis = {
        "recorded_move": "24/20 13/10",
        "best_move": "24/21 13/9",
        "equity_loss": 0.012,
        "candidates_json": json.dumps([{"rank": 1, "move": "24/21 13/9", "equity": 0.021, "diff": 0.0}]),
        "analysis_source": "xg_rollout",
    }
    with TestSession() as db:
        match = Match(filename="m.xg", format="xg")
        match.positions = [
            make_position(BoardState.opening(), (4, 3), **xg_analysis),
            make_position(b_dance, (6, 1), recorded_move="Cannot move"),
        ]
        db.add(match)
        db.commit()
        analyzed_id, dance_id = (p.id for p in match.positions)

    def override_get_db():
        with TestSession() as db:
            yield db

    def analyze(client: TestClient, position_id: int, stdout: str):
        proc = subprocess.CompletedProcess(args=["gnubg"], returncode=0, stdout=stdout, stderr="")
        with patch("app.engine.gnubg_cli.is_gnubg_available", return_value=True), patch(
            "app.engine.gnubg_cli.subprocess.run", return_value=proc
        ):
            return client.post(f"/api/matches/positions/{position_id}/analyze-gnubg?ply=2")

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            res = analyze(client, analyzed_id, "GNU Backgammon 1.08.003\nsomething unexpected\n")
            assert res.status_code == 503
            assert "Could not read any moves" in res.json()["detail"]
            with TestSession() as db:
                stored = db.get(Position, analyzed_id)
                assert {field: getattr(stored, field) for field in xg_analysis} == xg_analysis

            res = analyze(client, analyzed_id, OPENING_43_PLY2_STDOUT)
            assert res.status_code == 200
            assert res.json()["best_move"] == "13/10 13/9"
            assert res.json()["analysis_source"] == "gnubg_2ply"

            res = analyze(client, dance_id, DANCING_STDOUT)
            assert res.status_code == 200
            assert res.json()["best_move"] == "Cannot move"
    finally:
        app.dependency_overrides.pop(get_db, None)
        eng.dispose()
