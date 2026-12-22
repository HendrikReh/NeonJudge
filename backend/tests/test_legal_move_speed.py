"""Legal-move pruning and caching change the work done, never the result (NeonJudge-azw.14)."""

from __future__ import annotations

import random

import pytest

from app.engine import moves
from app.engine.board import BoardState
from app.engine.moves import _apply_single_die, generate_legal_moves
from app.evals import code_checks


def _all_plays(board: BoardState, dice: list[int], used: tuple[int, ...] = ()) -> set[tuple]:
    """Every (dice used, resulting board), following each order of play: the slow, unpruned definition."""
    out: set[tuple] = set()
    if dice:
        for src in range(25, 0, -1):
            applied = _apply_single_die(board, src, dice[0])
            if applied:
                out |= _all_plays(applied[0], dice[1:], (*used, dice[0]))
    return out or {(used, tuple(board.points))}


def _random_board(rng: random.Random) -> BoardState:
    points = [0] * 26
    for _ in range(rng.randint(2, 9)):
        points[rng.choice([25, *range(1, 25)])] += 1
    for _ in range(rng.randint(2, 9)):
        pt = rng.randint(1, 24)
        if points[pt] <= 0:
            points[pt] -= 1
    return BoardState(points)


@pytest.mark.parametrize("doubles", [True, False])
def test_pruned_generator_finds_exactly_the_legal_boards(doubles):
    rng = random.Random(14)
    for _ in range(60):
        board = _random_board(rng)
        d1, d2 = (rng.randint(1, 6),) * 2 if doubles else rng.sample(range(1, 7), 2)
        before = list(board.points)
        plays = _all_plays(board, [d1] * 4) if doubles else _all_plays(board, [d1, d2]) | _all_plays(board, [d2, d1])
        most = max(len(used) for used, _ in plays)
        plays = {(used, pts) for used, pts in plays if len(used) == most}
        if not doubles and most == 1:
            higher = max(used[0] for used, _ in plays)
            plays = {(used, pts) for used, pts in plays if used[0] == higher}

        legal = [tuple(after.points) for _, after in generate_legal_moves(board, (d1, d2))]
        assert len(legal) == len(set(legal))
        assert set(legal) == {pts for _, pts in plays}, (before, d1, d2)
        assert board.points == before


def test_doubles_do_not_revisit_the_same_board(monkeypatch):
    calls = 0
    real = moves._apply_single_die

    def _counting(*args):
        nonlocal calls
        calls += 1
        return real(*args)

    monkeypatch.setattr(moves, "_apply_single_die", _counting)
    generate_legal_moves(BoardState.from_point_maps({p: 1 for p in range(10, 25)}, {}), (1, 1))
    assert calls < 20_000  # about 38,000 when every order of play is followed


def test_responses_to_one_position_share_its_legal_moves(monkeypatch):
    calls = []
    monkeypatch.setattr(
        code_checks, "generate_legal_moves", lambda b, d: calls.append(d) or generate_legal_moves(b, d)
    )
    code_checks._legal_step_pairs.cache_clear()
    board = BoardState.opening()
    for text in ("8/5 6/5 makes the 5-point.", "24/21 is passive.", "13/10 brings a builder."):
        code_checks.hover_spans(board, (3, 1), "8/5 6/5", text)
    assert calls == [(3, 1)]

    # Another roll or another board is a different question.
    code_checks.hover_spans(board, (6, 1), "13/7 8/7", "13/7 8/7")
    changed = board.clone()
    changed.points[6] -= 1
    code_checks.hover_spans(changed, (3, 1), "8/5 6/5", "8/5 6/5")
    assert len(calls) == 3
