"""Tests for all 4 match format parsers: .mat, .sgf, .xg (binary RGMH+zlib), and .bgf (gzip XML)."""

import gzip
import struct
import zlib

from app.engine.board import BoardState
from app.parsers.registry import parse_match_file


def test_parse_mat_file():
    mat_content = b""" 5 point match

 Game 1
 Alice : 1                     Bob : 3
  1) 43: 24/20 13/10           61: 13/7 8/7
  2) 42: 8/4 6/4               32: 8/5* 7/5
"""
    parsed = parse_match_file(mat_content, "sample.mat")
    assert parsed.format == "mat"
    assert parsed.match_length == 5
    assert parsed.player_a == "Alice"
    assert parsed.player_b == "Bob"
    assert len(parsed.positions) == 4
    assert parsed.positions[-1].dice == (3, 2)
    assert parsed.positions[-1].recorded_move == "8/5* 7/5"
    assert parsed.positions[-1].analysis_source == "none"


def test_parse_sgf_with_embedded_analysis():
    sgf = b"""(;FF[4]GM[6]PB[Black]PW[White]MI[length:5][bs:1][ws:3]
;B[61mgig]A[13/7 8/7 | +0.245 | 56.1 16.4 0.7]A[24/18 8/7 | +0.088 | 52.3 13.8 0.6]
;W[43adlj]
)"""
    parsed = parse_match_file(sgf, "game.sgf")
    assert parsed.format == "sgf"
    assert len(parsed.positions) == 2
    assert parsed.positions[0].analysis_source == "gnubg"
    assert parsed.positions[0].best_move == "13/7 8/7"
    assert len(parsed.positions[0].candidates) == 2
    assert parsed.positions[0].candidates[1].diff == -0.157


def test_parse_xg_binary_rgmh_zlib():
    # Construct a minimal valid XG RGMH + zlib stream with HeaderMatch, HeaderGame, and MoveRecord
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
    # 1 embedded candidate at offset 160
    struct.pack_into("<i", rec_move, 160, 1)
    struct.pack_into("<8i", rec_move, 164, 13, 7, 8, 7, -1, -1, -1, -1)
    struct.pack_into("<4f", rec_move, 196, 0.245, 0.561, 0.164, 0.007)

    compressed = zlib.compress(bytes(rec_match + rec_game + rec_move))
    header = b"RGMH" + struct.pack("<iii", 1, 16, 0)
    parsed = parse_match_file(header + compressed, "match.xg")
    assert parsed.format == "xg"
    assert parsed.player_a == "Alice"
    assert parsed.player_b == "Bob"
    assert len(parsed.positions) == 1
    assert parsed.positions[0].dice == (6, 1)
    assert parsed.positions[0].recorded_move == "13/7 8/7"
    assert parsed.positions[0].analysis_source == "xg"
    assert parsed.positions[0].candidates[0].equity == 0.245


def test_parse_bgf_gzip_xml():
    xml = b"""<match player1="Hero" player2="Villain" matchLength="7">
  <game score1="2" score2="4" cube="1">
    <move player="1" dice="6-1" played="13/7 8/7">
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
