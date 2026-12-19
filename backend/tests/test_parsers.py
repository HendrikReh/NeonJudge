"""Tests for all 4 match format parsers: .mat, .sgf, .xg (binary RGMH+zlib + JSON), and .bgf."""

from __future__ import annotations

import gzip
import json
import struct
import zlib

import pytest

from app.engine.board import BoardState
from app.engine.moves import generate_legal_moves
from app.engine.xgid import encode_xgid
from app.parsers.registry import parse_match_file


# Sanitized real GNU Backgammon 1.08.003 analyzed SGF + matching MAT export
# (opening, hits, bar entries, and real `A[idx][mv E ver 3 ...]` analysis nodes)
REAL_GNUBG_SGF = b"""\
(;FF[4]GM[6]CA[UTF-8]AP[GNU Backgammon:1.08.003]MI[length:5][game:0][ws:0][bs:0]PW[Alice]PB[Bob]RU[Crawford]
;B[63aggj]A[0][aggj E ver 3 0.511234 0.125790 0.005268 0.136069 0.004445 0.023443 0C 0 1 0.000000 1][aglo E ver 3 0.505527 0.133481 0.006553 0.139972 0.006090 0.009994 0C 0 1 0.000000 1]
;W[64xrmi]A[0][xrmi E ver 3 0.459213 0.111124 0.003427 0.137723 0.005752 -0.153672 0C 0 1 0.000000 1][hbfb E ver 3 0.452024 0.131632 0.003652 0.144923 0.005921 -0.160819 0C 0 1 0.000000 1]
;B[41qrjn]A[0][qrjn E ver 3 0.512076 0.131847 0.004589 0.131726 0.006261 0.034442 0C 0 1 0.000000 1][qrlp E ver 3 0.492499 0.133079 0.005881 0.155097 0.010218 -0.052016 0C 0 1 0.000000 1]
;W[64yuxr]A[0][yuxr E ver 3 0.532569 0.143919 0.006886 0.118300 0.005253 0.127970 0C 0 1 0.000000 1][yuuo E ver 3 0.434870 0.102775 0.003559 0.161377 0.007181 -0.264486 0C 0 1 0.000000 1]
;B[51yeqr]A[0][yeqr E ver 3 0.431792 0.109820 0.004883 0.192078 0.016277 -0.320992 0C 0 1 0.000000 1][yalq E ver 3 0.403175 0.097300 0.003663 0.157533 0.009712 -0.375286 0C 0 1 0.000000 1]
)
"""

REAL_GNUBG_MAT = b"""\
; [EventDate "2026.12.19"]

 5 point match

 Game 1
 Alice : 0                      Bob : 0
  1)                             63: 24/18 18/15
  2) 64: 24/18 13/9              41: 8/7* 15/11
  3) 64: 25/21 24/18*            51: 25/20 8/7*
"""


def test_parse_mat_file_and_crawford_lifecycle():
    mat_content = b""" 5 point match

 Game 1
 Alice : 1                     Bob : 3
  1) 43: 24/20 13/10           61: 13/7 8/7
  2) 42: 8/4 6/4               32: 8/5* 7/5

 Game 2
 Alice : 4                     Bob : 3
  1) 31: 8/5 6/5               65: 24/13

 Game 3
 Alice : 4                     Bob : 4
  1) 53: 8/3 6/3               31: 8/5 6/5
"""
    parsed = parse_match_file(mat_content, "sample.mat")
    assert parsed.format == "mat"
    assert parsed.match_length == 5
    assert parsed.player_a == "Alice"
    assert parsed.player_b == "Bob"
    assert len(parsed.positions) == 8
    assert parsed.positions[3].dice == (3, 2)
    assert parsed.positions[3].recorded_move == "8/5* 7/5"
    assert parsed.positions[3].analysis_source == "none"

    # Game 1 (1-3): not Crawford; Game 2 (4-3): Crawford; Game 3 (4-4, DMP): post-Crawford (crawford=False)
    assert parsed.positions[0].crawford is False
    assert parsed.positions[4].crawford is True
    assert parsed.positions[6].crawford is False


def test_real_gnubg_sgf_and_mat_bit_for_bit_parity():
    sgf = parse_match_file(REAL_GNUBG_SGF, "real_gnubg.sgf")
    mat = parse_match_file(REAL_GNUBG_MAT, "real_gnubg.mat")

    assert sgf.format == "sgf"
    assert mat.format == "mat"
    assert len(sgf.positions) == len(mat.positions) == 5

    for sp, mp in zip(sgf.positions, mat.positions):
        assert sp.board.points == mp.board.points
        assert sp.dice == mp.dice
        assert sp.xgid == mp.xgid
        assert sp.legal_move_count == mp.legal_move_count
        assert sp.analysis_source == "gnubg"
        assert len(sp.candidates) == 2
        assert sp.best_move is not None
        assert sp.equity_loss == 0.0
        legal_boards = {tuple(b.points) for _, b in generate_legal_moves(sp.board, sp.dice)}
        for cand in sp.candidates:
            assert tuple(cand.resulting_board["points"]) in legal_boards

    # Spot-check real GNUBG bar-entry + hit decoding and equity extraction
    assert sgf.positions[3].recorded_move == "bar/21 24/18*"
    assert sgf.positions[3].candidates[0].equity == 0.128
    assert sgf.positions[3].candidates[0].win_pct == 53.3
    assert sgf.positions[3].candidates[1].diff == -0.392
    assert sgf.positions[4].recorded_move == "bar/20 8/7*"


def test_parse_sgf_with_pipe_analysis_and_special_chars_in_comments():
    # Uses real GNUBG SGF coordinates:
    # Black 13->7, 8->7 = l->r, q->r (`lrqr`); White 24->20, 13->10 = x->t, m->j (`xtmj`)
    sgf = b"""(;FF[4]GM[6]PB[Black (Pro); 1]PW[White]MI[length:5][bs:1][ws:3]C[Note with ) and ; inside]
;B[61lrqr]A[13/7 8/7 | +0.245 | 56.1 16.4 0.7]A[24/18 8/7 | +0.088 | 52.3 13.8 0.6]
;W[43xtmj]
)"""
    parsed = parse_match_file(sgf, "game.sgf")
    assert parsed.format == "sgf"
    assert parsed.player_a == "Black (Pro); 1"
    assert len(parsed.positions) == 2
    assert parsed.positions[0].recorded_move == "13/7 8/7"
    assert parsed.positions[0].analysis_source == "gnubg"
    assert parsed.positions[0].best_move == "13/7 8/7"
    assert parsed.positions[0].equity_loss == 0.0
    assert len(parsed.positions[0].candidates) == 2
    assert parsed.positions[0].candidates[1].diff == -0.157
    assert parsed.positions[1].recorded_move == "24/20 13/10"


def test_parse_xg_binary_rgmh_with_thumbnail_noise_and_json_turn_minus_1():
    rec_match = bytearray(2560)
    rec_match[8] = 0  # XG_HEADER_MATCH
    rec_match[9] = 5
    rec_match[10:15] = b"Alice"
    rec_match[50] = 3
    rec_match[51:54] = b"Bob"
    struct.pack_into("<i", rec_match, 92, 5)

    rec_game = bytearray(2560)
    rec_game[8] = 1  # XG_HEADER_GAME
    struct.pack_into("<ii", rec_game, 12, 1, 3)

    rec_move = bytearray(2560)
    rec_move[8] = 3  # XG_MOVE
    board = BoardState.opening()
    struct.pack_into("<26b", rec_move, 12, *board.points)
    struct.pack_into("<i", rec_move, 64, 1)  # ActiveP
    struct.pack_into("<8i", rec_move, 68, 13, 7, 8, 7, -1, -1, -1, -1)
    struct.pack_into("<2i", rec_move, 100, 6, 1)
    struct.pack_into("<i", rec_move, 160, 1)
    struct.pack_into("<8i", rec_move, 164, 13, 7, 8, 7, -1, -1, -1, -1)
    struct.pack_into("<4f", rec_move, 196, 0.245, 0.561, 0.164, 0.007)

    compressed = zlib.compress(bytes(rec_match + rec_game + rec_move))
    # Embed fake JPEG thumbnail bytes containing a false-positive zlib magic (0x78 0x9c)
    fake_thumb = b"\xff\xd8\xff\xe0\x78\x9c\x00\x01\x02\x03\xff\xd9"
    header = b"RGMH" + struct.pack("<iii", 1, 16, len(fake_thumb))
    parsed = parse_match_file(header + fake_thumb + compressed, "match.xg")
    assert parsed.format == "xg"
    assert parsed.player_a == "Alice"
    assert parsed.player_b == "Bob"
    assert len(parsed.positions) == 1
    assert parsed.positions[0].dice == (6, 1)
    assert parsed.positions[0].recorded_move == "13/7 8/7"
    assert parsed.positions[0].analysis_source == "xg"
    assert parsed.positions[0].candidates[0].equity == 0.245

    # XG JSON export with turn=-1 canonicalizes board, cube_owner, and scores to turn=1
    b_hit = BoardState.from_point_maps(
        you={24: 2, 13: 4, 8: 2, 7: 2, 6: 5},
        opp={1: 1, 5: 1, 12: 4, 15: 1, 17: 2, 19: 4, 21: 2},
    )
    unflipped_xgid = encode_xgid(
        b_hit.swap_sides(),
        cube_value=2,
        cube_owner=-1,
        turn=-1,
        dice=(3, 2),
        score_player=3,
        score_opp=2,
        match_length=7,
    )
    xg_json = json.dumps({
        "player_a": "Alice",
        "player_b": "Bob",
        "match_length": 7,
        "positions": [
            {
                "xgid": unflipped_xgid,
                "dice": [3, 2],
                "recorded_move": "7/5 8/5*",
                "candidates": [
                    {"move": "8/5* 7/5", "equity": 0.512, "diff": 0.0, "win_pct": 62.4, "gammon_pct": 24.1, "bg_pct": 1.4},
                ],
            }
        ],
    }).encode("utf-8")
    parsed_json = parse_match_file(xg_json, "export.xg")
    p0 = parsed_json.positions[0]
    assert p0.board.points == b_hit.points
    assert p0.cube_owner == 1
    assert (p0.away_player, p0.away_opp) == (5, 4)
    assert p0.equity_loss == 0.0


def test_parse_bgf_gzip_xml_json_and_smile_detection():
    xml = b"""<match player1="Hero" player2="Villain" matchLength="7">
  <game score1="2" score2="4" cube="1">
    <move player="1" dice="6-1" played="8/7 13/7">
      <candidate move="13/7 8/7" equity="0.245" win="56.1" gammon="16.4" bg="0.7" />
      <candidate move="24/18 8/7" equity="0.088" win="52.3" gammon="13.8" bg="0.6" />
    </move>
  </game>
</match>"""
    gz = gzip.compress(xml)
    parsed = parse_match_file(gz, "match.bgf")
    assert parsed.format == "bgf"
    assert parsed.match_length == 7
    assert len(parsed.positions) == 1
    assert parsed.positions[0].analysis_source == "bgblitz"
    assert parsed.positions[0].best_move == "13/7 8/7"
    assert parsed.positions[0].equity_loss == 0.0  # board-parity match (`8/7 13/7` == `13/7 8/7`)

    # BGBlitz JSON export (`bgf2json`-style)
    b = BoardState.opening()
    bgf_json = json.dumps({
        "player_a": "Hero",
        "player_b": "Villain",
        "match_length": 5,
        "positions": [
            {
                "xgid": encode_xgid(b, dice=(3, 1), match_length=5),
                "dice": [3, 1],
                "recorded_move": "8/5 6/5",
                "candidates": [{"move": "8/5 6/5", "equity": 0.219, "diff": 0.0, "win_pct": 55.1}],
            }
        ],
    }).encode("utf-8")
    parsed_bgf_json = parse_match_file(bgf_json, "converted.bgf")
    assert parsed_bgf_json.format == "bgf"
    assert parsed_bgf_json.positions[0].analysis_source == "bgblitz"

    # Native BGBlitz Smile binary .bgf raises an actionable error instead of silently returning 0 moves
    smile_bgf = b'{"version":1,"format":"smile"}\n' + gzip.compress(b":)\n\x00dummy")
    with pytest.raises(ValueError, match="Smile-binary"):
        parse_match_file(smile_bgf, "native.bgf")
