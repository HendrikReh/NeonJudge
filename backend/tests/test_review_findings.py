"""Regression tests for the P2 findings of the 2026-12-21 codebase review (NeonJudge-azw)."""

from __future__ import annotations

import json
from typing import get_args

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import schemas
from app.db.database import Base, compact_stored_candidates, get_db
from app.db.models import BenchmarkItem, Position
from app.engine.analysis import compact_candidates
from app.engine.board import BoardState
from app.engine.moves import apply_move_notation
from app.main import app
from app.parsers.xg_parser import parse_xg_bytes
from app.prompts import representations
from app.prompts.templates import BOARD_REPS, build_checkerplay_prompt
from app.runners.registry import SUPPORTED_PROVIDERS


@pytest.fixture()
def env(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'findings.db'}", connect_args={"check_same_thread": False})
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
    seeded = client.post("/api/seed-demo").json()
    yield client, factory, seeded["benchmark_id"], seeded["session_id"]
    app.dependency_overrides.clear()


def _reviews(client, session_id):
    return [r for it in client.get(f"/api/reviews/sessions/{session_id}").json()["items"] for r in it["reviews"]]


def _mode(client, bm_id, **fields):
    return client.post(f"/api/taxonomy/{bm_id}", json={"code": "TEMP", "name": "Temp", **fields}).json()["id"]


# --- NeonJudge-azw.3 -------------------------------------------------------------------------


def test_deleting_a_failure_mode_untags_reviews_so_a_reused_id_starts_empty(env):
    client, _factory, bm_id, sess_id = env
    review_ids = [r["review_id"] for r in _reviews(client, sess_id)][:3]
    mode_id = _mode(client, bm_id, severity="tolerable")
    assigned = client.post(
        f"/api/taxonomy/{bm_id}/assign", json={"review_ids": review_ids, "failure_mode_id": mode_id}
    ).json()
    assert assigned["assigned_count"] == 3

    client.delete(f"/api/taxonomy/mode/{mode_id}")
    assert all(mode_id not in r["failure_mode_ids"] for r in _reviews(client, sess_id))

    new_id = _mode(client, bm_id, code="NEW")
    assert new_id == mode_id  # SQLite reuses the freed id: the case that used to inherit the old tags
    modes = client.get(f"/api/taxonomy/{bm_id}").json()["failure_modes"]
    assert next(m for m in modes if m["id"] == new_id)["count"] == 0


def test_failure_modes_of_another_benchmark_are_rejected(env):
    client, _factory, bm_id, sess_id = env
    other_bm = client.post("/api/benchmarks", json={"name": "Other"}).json()["id"]
    foreign = _mode(client, other_bm)
    review = _reviews(client, sess_id)[0]["review_id"]

    assert client.patch(f"/api/reviews/{review}", json={"failure_mode_ids": [foreign]}).status_code == 422
    res = client.post(f"/api/taxonomy/{other_bm}/assign", json={"review_ids": [review], "failure_mode_id": foreign})
    assert res.json()["assigned_count"] == 0
    assert foreign not in _reviews(client, sess_id)[0]["failure_mode_ids"]


# --- NeonJudge-azw.4 -------------------------------------------------------------------------


def test_stored_nan_candidates_are_repaired_and_the_match_loads(env):
    client, factory, _bm_id, _sess_id = env
    with factory() as db:
        pos = db.query(Position).first()
        match_id, pos_id = pos.match_id, pos.id
        good = {"rank": 1, "move": "8/5 6/5", "equity": 0.2, "win_pct": 55.0, "gammon_pct": 15.0, "bg_pct": 0.5}
        bad = {**good, "rank": 2, "gammon_pct": -1e39, "bg_pct": float("nan")}
        pos.candidates_json = json.dumps([good, bad])
        db.commit()

    assert compact_stored_candidates(factory.kw["bind"]) == 1
    assert compact_stored_candidates(factory.kw["bind"]) == 0

    res = client.get(f"/api/matches/{match_id}/positions?hide_forced=false")
    assert res.status_code == 200
    first, second = next(p for p in res.json() if p["id"] == pos_id)["candidates"]
    assert (first["equity"], first["win_pct"], first["bg_pct"]) == (0.2, 55.0, 0.5)
    assert (second["equity"], second["win_pct"], second["gammon_pct"], second["bg_pct"]) == (0.2, None, None, None)


def test_nan_in_a_json_export_is_imported_as_unknown():
    cand = '{"move": "8/5 6/5", "equity": 0.1, "win_pct": 55.0, "gammon_pct": NaN, "bg_pct": Infinity}'
    data = (
        '{"positions": [{"xgid": "XGID=-b----E-C---eE---c-e----B-:0:0:1:31:0:0:0:0:10", '
        f'"recorded_move": "8/5 6/5", "equity_loss": NaN, "candidates": [{cand}]}}]}}'
    )
    pos = parse_xg_bytes(data.encode(), "export.json").positions[0]
    stored = compact_candidates(pos.board, [c.to_dict() for c in pos.candidates])
    json.dumps(stored, allow_nan=False)
    assert pos.equity_loss in (None, 0.0)


def _prompt(**overrides):
    args = dict(
        board=BoardState.opening(), xgid="XGID=x", dice=(3, 1), match_length=13, away_player=5, away_opp=7,
        crawford=False, cube_value=2, cube_owner=1, target_move="8/5 6/5", contrast_move=None, candidates=[],
    )
    return build_checkerplay_prompt(**{**args, **overrides})


def test_engine_prompt_accepts_unknown_gammon_rates():
    cand = {"rank": 1, "move": "8/5 6/5", "equity": 0.1, "win_pct": 55.0, "gammon_pct": None, "bg_pct": None}
    assert "Win 55.0%" in _prompt(candidates=[cand], prompt_mode="engine_grounded").user_prompt


# --- NeonJudge-azw.5 -------------------------------------------------------------------------


def test_vision_image_shows_the_same_cube_as_the_prompt(monkeypatch, tmp_path):
    seen = {}

    def _spy(**kwargs):
        seen.update(kwargs)
        return tmp_path / "board.png"

    monkeypatch.setattr(representations, "render_board_png", _spy)
    rendered = _prompt(board_rep="vision_png", renders_dir=tmp_path)
    assert seen["cube_label"] == "2 (Owned by You)"
    assert f"Doubling Cube: {seen['cube_label']}" in rendered.user_prompt


# --- NeonJudge-azw.7 -------------------------------------------------------------------------


def test_imported_trace_is_checked_against_the_fallback_contrast(env):
    client, factory, bm_id, _sess_id = env
    with factory() as db:
        item = db.query(BenchmarkItem).filter(BenchmarkItem.benchmark_id == bm_id).first()
        item.contrast_move = None
        db.commit()
        contrast, target, board, item_id = item.resolved_contrast, item.resolved_target, item.position.board_state, item.id
    assert contrast and contrast != target
    pips = apply_move_notation(board, contrast)[0].you_pips

    text = f"{target} is best. After {contrast} your pip count would be {pips}."
    res = client.post(
        "/api/experiments/import-traces",
        json={"benchmark_id": bm_id, "model_id": "m", "traces": [{"benchmark_item_id": item_id, "response_text": text}]},
    )
    assert res.status_code == 200
    assert res.json()["run"]["code_eval_pass_count"] == 1


# --- NeonJudge-azw.8 -------------------------------------------------------------------------


def test_closed_vocabularies_match_the_code_that_uses_them():
    assert set(get_args(schemas.BoardRep)) == set(BOARD_REPS)
    assert set(schemas.PROVIDERS) == {"mock", *SUPPORTED_PROVIDERS}


def test_unknown_enum_values_are_rejected_instead_of_replaced(env):
    client, factory, bm_id, sess_id = env
    with factory() as db:
        item = db.query(BenchmarkItem).filter(BenchmarkItem.benchmark_id == bm_id).first()
        item_id, position_id = item.id, item.position_id
    mock = [{"provider": "mock", "model_id": "m"}]
    launch = {"benchmark_id": bm_id, "models": mock}
    bad = [
        ("post", "/api/reviews/sessions", {"benchmark_id": bm_id, "reveal_policy": "strict-blind"}),
        ("post", f"/api/taxonomy/{bm_id}", {"code": "X", "name": "X", "severity": "minor"}),
        ("post", f"/api/benchmarks/{bm_id}/items", {"position_id": position_id, "dataset_split": "tset"}),
        ("patch", f"/api/benchmarks/items/{item_id}", {"framing_mode": "bogus"}),
        ("post", "/api/experiments/run", {**launch, "prompt_modes": ["bogus"]}),
        ("post", "/api/experiments/run", {**launch, "board_reps": ["bogus"]}),
        ("post", "/api/experiments/run", {**launch, "framing_mode": "bogus"}),
        ("post", "/api/experiments/run", {**launch, "models": [{"provider": "bogus", "model_id": "m"}]}),
        ("post", "/api/judges/run", {"session_id": sess_id, "judge_provider": "bogus"}),
        ("post", "/api/judges/run", {"session_id": sess_id, "target_splits": ["tset"]}),
        ("post", "/api/export/import-bundle", {"bundle": {"benchmark": {"items": [{"dataset_split": "tset"}]}}}),
    ]
    for method, url, body in bad:
        assert getattr(client, method)(url, json=body).status_code == 422, (url, body)
