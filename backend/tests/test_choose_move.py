"""Blind move selection (`choose_move`) scored by engine equity loss (NeonJudge-xn1.14)."""

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.database import Base, get_db
from app.db.models import BenchmarkItem, LLMResponse
from app.engine.board import BoardState
from app.evals.move_choice import extract_chosen_move, score_move_choice
from app.main import app
from app.prompts.templates import build_checkerplay_prompt


@pytest.fixture()
def env(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'choose.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=eng)

    def override_get_db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    bm_id = client.post("/api/seed-demo").json()["benchmark_id"]
    yield client, factory, bm_id
    app.dependency_overrides.clear()


def _first_item(factory):
    with factory() as db:
        item = db.query(BenchmarkItem).order_by(BenchmarkItem.id).first()
        pos = item.position
        return pos.board_state, pos.dice_pair, json.loads(pos.candidates_json), pos, item.resolved_target


def _prompt(pos, target, candidates, **kw):
    return build_checkerplay_prompt(
        board=pos.board_state, xgid=pos.xgid, dice=pos.dice_pair, match_length=pos.match_length,
        away_player=pos.away_player, away_opp=pos.away_opp, crawford=pos.crawford,
        cube_value=pos.cube_value, cube_owner=pos.cube_owner, target_move=target,
        contrast_move=candidates[1]["move"], candidates=candidates, **kw,
    )


def test_choose_move_prompt_never_shows_the_answer(env, tmp_path):
    _client, factory, _ = env
    _board, _dice, cands, pos, target = _first_item(factory)
    for rep in ("structured_points", "structured_xgid", "ascii_board", "vision_png"):
        p = _prompt(pos, target, cands, prompt_mode="position_only", board_rep=rep, framing_mode="choose_move", renders_dir=tmp_path)
        for c in cands:
            assert c["move"] not in p.full_text, (rep, c["move"])
        assert "Engine Analysis" not in p.full_text and "MOVE:" in p.user_prompt
        assert "arrows showing" not in p.full_text
    with pytest.raises(ValueError):
        _prompt(pos, target, cands, prompt_mode="engine_grounded", framing_mode="choose_move")
    with pytest.raises(ValueError):
        _prompt(pos, target, cands, prompt_mode="position_only", board_rep="before_after_diff", framing_mode="choose_move")


@pytest.mark.parametrize(
    "text, chosen",
    [
        ("MOVE: 8/5* 7/5\nBecause...", "8/5* 7/5"),
        ("**Move:** 13/10 13/11.", "13/10 13/11"),
        ("Best move = 24/22 13/10", "24/22 13/10"),
        ("> MOVE - bar/22 13/11", "bar/22 13/11"),
        ("MOVE: cannot move (dance)", "cannot move"),
        ("I would play 8/5* 7/5 here.", None),
        ("MOVE: the safe play", None),
    ],
)
def test_extract_chosen_move(text, chosen):
    assert extract_chosen_move(text) == chosen


def test_choices_are_scored_by_resulting_board(env):
    _client, factory, _ = env
    board, dice, cands, _pos, _target = _first_item(factory)
    assert dice == (3, 2)
    best = score_move_choice(board, dice, cands, "MOVE: 7/5 8/5*")  # reordered halves = same play
    assert best["status"] == "best" and best["equity_loss"] == 0.0 and best["blunder"] is False
    listed = score_move_choice(board, dice, cands, "MOVE: 13/11 8/5*")
    assert listed["status"] == "listed" and listed["equity_loss"] == 0.048 and listed["blunder"] is False
    worst = score_move_choice(board, dice, cands, "MOVE: 24/22 13/10")
    assert worst["equity_loss"] == 0.118 and worst["blunder"] is True
    unlisted = score_move_choice(board, dice, cands, "MOVE: 13/10/8")  # legal, outside the analysed list
    assert unlisted["status"] == "unlisted" and unlisted["lower_bound"] and unlisted["equity_loss"] == 0.118
    assert score_move_choice(board, dice, cands, "MOVE: 13/8 13/10")["status"] == "illegal"  # 8 pips on 3-2
    assert score_move_choice(board, dice, cands, "MOVE: 13/10")["status"] == "illegal"  # half a roll
    assert score_move_choice(board, dice, cands, "No move line at all")["status"] == "missing"
    assert score_move_choice(board, dice, [], "MOVE: 8/5* 7/5")["status"] == "unscored"


def _opening_board() -> BoardState:
    pts = [0] * 26
    for p, n in {24: 2, 13: 5, 8: 3, 6: 5}.items():
        pts[p] = n
    for p, n in {1: -2, 12: -5, 17: -3, 19: -5}.items():
        pts[p] = n
    return BoardState(points=pts)


OPENING_31_CANDIDATES = [
    {"move": "8/5 6/5", "rank": 1, "equity": 0.16, "diff": 0.0},
    {"move": "24/23 13/10", "rank": 2, "equity": 0.0, "diff": -0.16},
]


@pytest.mark.parametrize(
    "move_line",
    [
        "MOVE: 8/5 6/5 4/3",  # the 4-point is empty: ghost checker
        "MOVE: 8/5 6/5 3/2 2/1",  # four steps on a non-double, all from empty points
        "MOVE: 8/5 6/5 bar/22",  # nothing on the bar
        "MOVE: 8/5 6/5 26/20",  # not a point at all
    ],
)
def test_unplayable_extra_steps_make_the_choice_illegal(move_line):
    """Every step on the MOVE: line must be played; skipping the unplayable ones is not the best play (#40)."""
    board = _opening_board()
    assert score_move_choice(board, (3, 1), OPENING_31_CANDIDATES, "MOVE: 8/5 6/5")["status"] == "best"
    result = score_move_choice(board, (3, 1), OPENING_31_CANDIDATES, move_line)
    assert result["status"] == "illegal", result
    assert result["equity_loss"] is None and result["blunder"] is None


def test_launch_rejects_configurations_that_leak_the_answer(env):
    client, _factory, bm_id = env
    base = {"benchmark_id": bm_id, "models": [{"provider": "mock", "model_id": "demo-elite-claude"}], "framing_mode": "choose_move"}
    res = client.post("/api/experiments/run", json={**base, "prompt_modes": ["position_only", "engine_grounded"]})
    assert res.status_code == 400 and "position_only" in res.json()["detail"]
    res = client.post("/api/experiments/run", json={**base, "board_reps": ["before_after_diff"]})
    assert res.status_code == 400 and "before_after_diff" in res.json()["detail"]


def test_choose_move_runs_end_to_end(env):
    client, factory, bm_id = env
    models = [
        {"provider": "mock", "model_id": "demo-grandmaster-opus"},
        {"provider": "mock", "model_id": "demo-local-quant-omlx"},
    ]
    res = client.post(
        "/api/experiments/run",
        json={"benchmark_id": bm_id, "models": models, "framing_mode": "choose_move", "board_reps": ["structured_points"]},
    )
    assert res.status_code == 200
    run_ids = {r["id"] for r in res.json()["runs"]}

    with factory() as db:
        rows = db.query(LLMResponse).filter(LLMResponse.run_id.in_(run_ids)).all()
        assert len(rows) == 6
        for r in rows:
            mc = json.loads(r.move_choice_json)
            target = r.benchmark_item.resolved_target
            assert target not in r.rendered_prompt_text  # the answer never reaches the model
            if "grandmaster" in r.run.model_id:
                assert mc["status"] == "best" and mc["equity_loss"] == 0.0
            else:
                assert mc["status"] == "listed" and mc["equity_loss"] > 0
            # Code checks judge the explanation against the model's own play.
            checks = {c["id"]: c for c in json.loads(r.code_eval_json)["checks"]}
            assert checks["CODE_TARGET_MENTIONED"]["passed"]

    sid = client.post("/api/reviews/sessions", json={"benchmark_id": bm_id, "name": "choose", "blind_mode": False}).json()["id"]
    session = client.get(f"/api/reviews/sessions/{sid}").json()
    choose_reviews = [r for b in session["items"] for r in b["reviews"] if r["move_choice"]]
    assert len(choose_reviews) == 6

    analytics = client.get(f"/api/analytics/session/{sid}").json()
    rows = [r for r in analytics["leaderboard"] if r["framing_mode"] == "choose_move"]
    assert len(rows) == 2  # kept apart from the seeded explain-the-target runs
    gm = next(r for r in rows if "grandmaster" in r["model_id"])["move_selection"]
    lq = next(r for r in rows if "local-quant" in r["model_id"])["move_selection"]
    assert gm["choices"] == 3 and gm["avg_equity_loss"] == 0.0 and gm["best_rate"] == 100.0 and gm["blunder_rate"] == 0.0
    assert lq["avg_equity_loss"] > 0 and lq["best_rate"] == 0.0 and lq["blunder_rate_ci"] is not None
    explain_rows = [r for r in analytics["leaderboard"] if r["framing_mode"] != "choose_move"]
    assert explain_rows and all(r["move_selection"] is None for r in explain_rows)
