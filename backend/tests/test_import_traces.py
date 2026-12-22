"""External trace import and benchmark input export for NeonDojo integration (NeonJudge-stm)."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.database import Base, get_db
from app.db.models import LLMResponse
from app.engine.xgid import decode_xgid, encode_xgid
from app.main import app


@pytest.fixture()
def env(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'import_traces.db'}", connect_args={"check_same_thread": False})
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
    yield client, factory, seeded["benchmark_id"]
    app.dependency_overrides.clear()


def _flip_xgid_to_turn_minus_one(xgid: str) -> str:
    parsed = decode_xgid(xgid)
    return encode_xgid(
        board=parsed.board.swap_sides(),
        cube_value=parsed.cube_value,
        cube_owner=-parsed.cube_owner,
        turn=-1,
        dice=parsed.dice,
        score_player=parsed.score_opp,
        score_opp=parsed.score_player,
        crawford=parsed.crawford,
        match_length=parsed.match_length,
        max_cube=parsed.max_cube,
    )


def test_export_benchmark_inputs_schema(env):
    client, _factory, bm_id = env

    resp = client.get(f"/api/benchmarks/{bm_id}/export-inputs")
    assert resp.status_code == 200
    data = resp.json()
    assert data["schema_version"] == "1.0"
    assert data["benchmark_id"] == bm_id
    assert data["item_count"] == len(data["items"])
    assert data["item_count"] >= 2

    first = data["items"][0]
    for key in (
        "benchmark_item_id",
        "dataset_split",
        "framing_mode",
        "xgid",
        "dice",
        "match_length",
        "away_player",
        "away_opp",
        "crawford",
        "cube_value",
        "cube_owner",
        "target_move",
        "board",
        "candidates",
    ):
        assert key in first
    assert isinstance(first["dice"], list) and len(first["dice"]) == 2
    assert len(first["board"]["points"]) == 26
    assert len(first["candidates"]) >= 1

    assert client.get("/api/benchmarks/999999/export-inputs").status_code == 404


def test_import_traces_code_checks_blinding_and_analytics(env):
    client, factory, bm_id = env
    manifest = client.get(f"/api/benchmarks/{bm_id}/export-inputs").json()
    item0, item1 = manifest["items"][0], manifest["items"][1]

    # Match item0 by benchmark_item_id (passing trace with inline <think> tag)
    # Match item1 by flipped turn=-1 XGID (failing trace with a ghost/illegal move using actual die)
    flipped_xgid = _flip_xgid_to_turn_minus_one(item1["xgid"])
    d1 = item1["dice"][0]
    pts1 = item1["board"]["points"]
    empty_from = next(p for p in range(24, d1, -1) if pts1[p] <= 0)
    illegal_move = f"{empty_from}/{empty_from - d1}"
    payload = {
        "benchmark_id": bm_id,
        "source_app": "neondojo",
        "model_provider": "omlx",
        "model_id": "Qwen4-35B-A3B-4bit",
        "effort": "low",
        "prompt_label": "neondojo-facts-v1",
        "prompt_mode": "engine_grounded",
        "board_rep": "neondojo_facts",
        "framing_mode": "item_default",
        "metadata": {"app_version": "0.4.0", "facts_builder": "v1"},
        "traces": [
            {
                "benchmark_item_id": item0["benchmark_item_id"],
                "rendered_prompt_text": "NeonDojo prompt with precomputed pip count and prime facts.",
                "response_text": (
                    f"<think>Internal reasoning about {item0['target_move']}.</think>"
                    f"Playing {item0['target_move']} is best because it builds structure and keeps tempo."
                ),
                "latency_ms": 1450,
                "tokens_per_sec": 92.5,
                "input_tokens": 510,
                "output_tokens": 120,
                "thinking_tokens": 240,
                "cost_usd": 0.0,
            },
            {
                "xgid": flipped_xgid,
                "rendered_prompt_text": "NeonDojo prompt for item 1.",
                "response_text": f"Play {item1['target_move']} instead of {illegal_move}.",
                "latency_ms": 1200,
                "tokens_per_sec": 88.0,
            },
        ],
    }

    res = client.post("/api/experiments/import-traces", json=payload)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["imported_traces"] == 2
    run = body["run"]
    assert run["imported"] is True
    assert run["source_app"] == "neondojo"
    assert run["model_provider"] == "omlx"
    assert run["effort"] == "low"
    assert run["model_label"] == "Qwen4-35B-A3B-4bit · effort low"
    assert run["prompt_label"] == "neondojo-facts-v1"
    assert run["board_rep"] == "neondojo_facts"
    assert run["status"] == "completed"
    assert run["response_count"] == 2
    assert run["code_eval_pass_count"] == 1

    # Verify <think> tag extraction & deterministic code check details in DB
    with factory() as db:
        resps = (
            db.query(LLMResponse)
            .filter(LLMResponse.run_id == run["id"])
            .order_by(LLMResponse.benchmark_item_id.asc())
            .all()
        )
        assert len(resps) == 2
        assert resps[0].thinking_trace == f"Internal reasoning about {item0['target_move']}."
        assert "<think>" not in resps[0].response_text
        assert resps[0].code_eval_passed is True
        check_ids = {c["id"] for c in json.loads(resps[0].code_eval_json)["checks"]}
        assert {"CODE_BAR_ENTRY_OK", "CODE_HIT_ROLLS_OK", "CODE_DANCE_ROLLS_OK"} <= check_ids
        assert resps[1].code_eval_passed is False
        failed_ids = [c["id"] for c in json.loads(resps[1].code_eval_json)["checks"] if not c["passed"]]
        assert "CODE_NO_GHOST_CHECKER" in failed_ids

    # Verify run appears in GET /api/experiments/runs
    runs = client.get(f"/api/experiments/runs?benchmark_id={bm_id}").json()
    matched = [r for r in runs if r["id"] == run["id"]]
    assert len(matched) == 1
    assert matched[0]["prompt_label"] == "neondojo-facts-v1"
    assert matched[0]["imported"] is True

    # Verify server-side blinding in strict_blind ReviewSession + analytics grouping after finalize
    sess = client.post(
        "/api/reviews/sessions",
        json={
            "benchmark_id": bm_id,
            "name": "Blinded NeonDojo Session",
            "blind_mode": True,
            "reveal_policy": "strict_blind",
        },
    ).json()
    sess_id = sess["id"]

    detail = client.get(f"/api/reviews/sessions/{sess_id}").json()
    for block in detail["items"]:
        for rev in block["reviews"]:
            assert rev["revealed"] is False
            assert rev["model_id"] is None
            assert rev["model_provider"] is None
            assert rev["prompt_mode"] is None
            assert rev["board_rep"] is None
            assert rev["rendered_prompt_text"] is None
            assert rev["thinking_trace"] is None
            # Label every trace so analytics computes Pass-All metrics
            upd = client.patch(f"/api/reviews/{rev['review_id']}", json={"verdict": "pass"})
            assert upd.status_code == 200

    fin = client.post(f"/api/reviews/sessions/{sess_id}/finalize")
    assert fin.status_code == 200

    analytics = client.get(f"/api/analytics/session/{sess_id}").json()
    pv_labels = {row["prompt_label"]: row for row in analytics["prompt_version_ablation"]}
    assert "neondojo-facts-v1" in pv_labels
    assert pv_labels["neondojo-facts-v1"]["total"] == 2
    assert pv_labels["neondojo-facts-v1"]["code_eval_pass_rate"] == 50.0

    lb_match = [
        row
        for row in analytics["leaderboard"]
        if row["model_id"] == "Qwen4-35B-A3B-4bit · effort low" and row["prompt_label"] == "neondojo-facts-v1"
    ]
    assert len(lb_match) == 1
    assert lb_match[0]["board_rep"] == "neondojo_facts"


def test_import_traces_choose_move_and_multi_sample(env):
    client, factory, bm_id = env
    manifest = client.get(f"/api/benchmarks/{bm_id}/export-inputs").json()
    item0 = manifest["items"][0]

    # choose_move must enforce position_only and reject before_after_diff
    bad_mode = client.post(
        "/api/experiments/import-traces",
        json={
            "benchmark_id": bm_id,
            "model_id": "dojo-model",
            "prompt_mode": "engine_grounded",
            "framing_mode": "choose_move",
            "traces": [{"benchmark_item_id": item0["benchmark_item_id"], "response_text": f"MOVE: {item0['target_move']}"}],
        },
    )
    assert bad_mode.status_code == 422

    bad_rep = client.post(
        "/api/experiments/import-traces",
        json={
            "benchmark_id": bm_id,
            "model_id": "dojo-model",
            "prompt_mode": "position_only",
            "board_rep": "before_after_diff",
            "framing_mode": "choose_move",
            "traces": [{"benchmark_item_id": item0["benchmark_item_id"], "response_text": f"MOVE: {item0['target_move']}"}],
        },
    )
    assert bad_rep.status_code == 422

    ok = client.post(
        "/api/experiments/import-traces",
        json={
            "benchmark_id": bm_id,
            "source_app": "neondojo",
            "model_id": "dojo-choose-model",
            "prompt_label": "neondojo-blind-v2",
            "prompt_mode": "position_only",
            "board_rep": "neondojo_facts",
            "framing_mode": "choose_move",
            "traces": [
                {
                    "benchmark_item_id": item0["benchmark_item_id"],
                    "sample_index": 0,
                    "response_text": f"MOVE: {item0['target_move']}\nStrongest play on the board.",
                },
                {
                    "benchmark_item_id": item0["benchmark_item_id"],
                    "sample_index": 1,
                    "response_text": f"MOVE: {item0['target_move']}\nRepeats the same best play.",
                },
            ],
        },
    )
    assert ok.status_code == 200, ok.text
    run = ok.json()["run"]
    assert run["n_samples"] == 2
    assert run["code_eval_pass_count"] == 2

    with factory() as db:
        resps = db.query(LLMResponse).filter(LLMResponse.run_id == run["id"]).all()
        assert len(resps) == 2
        for resp in resps:
            mc = json.loads(resp.move_choice_json)
            assert mc["status"] == "best"
            assert mc["equity_loss"] == 0.0
            assert mc["blunder"] is False


def test_import_traces_validation_and_secret_redaction(env):
    client, _factory, bm_id = env
    manifest = client.get(f"/api/benchmarks/{bm_id}/export-inputs").json()
    item0 = manifest["items"][0]

    # Missing benchmark
    r404 = client.post(
        "/api/experiments/import-traces",
        json={
            "benchmark_id": 999999,
            "model_id": "m",
            "traces": [{"benchmark_item_id": item0["benchmark_item_id"], "response_text": "hi"}],
        },
    )
    assert r404.status_code == 404

    # Empty traces list
    assert (
        client.post(
            "/api/experiments/import-traces",
            json={"benchmark_id": bm_id, "model_id": "m", "traces": []},
        ).status_code
        == 422
    )

    # Unknown benchmark_item_id
    assert (
        client.post(
            "/api/experiments/import-traces",
            json={"benchmark_id": bm_id, "model_id": "m", "traces": [{"benchmark_item_id": 987654, "response_text": "x"}]},
        ).status_code
        == 422
    )

    # Unknown xgid
    assert (
        client.post(
            "/api/experiments/import-traces",
            json={"benchmark_id": bm_id, "model_id": "m", "traces": [{"xgid": "XGID=unknown", "response_text": "x"}]},
        ).status_code
        == 422
    )

    # Missing both benchmark_item_id and xgid
    assert (
        client.post(
            "/api/experiments/import-traces",
            json={"benchmark_id": bm_id, "model_id": "m", "traces": [{"response_text": "x"}]},
        ).status_code
        == 422
    )

    # Duplicate (benchmark_item_id, sample_index)
    assert (
        client.post(
            "/api/experiments/import-traces",
            json={
                "benchmark_id": bm_id,
                "model_id": "m",
                "traces": [
                    {"benchmark_item_id": item0["benchmark_item_id"], "sample_index": 0, "response_text": "a"},
                    {"benchmark_item_id": item0["benchmark_item_id"], "sample_index": 0, "response_text": "b"},
                ],
            },
        ).status_code
        == 422
    )

    # Error message redacts query secrets and marks run completed_with_errors
    err_res = client.post(
        "/api/experiments/import-traces",
        json={
            "benchmark_id": bm_id,
            "model_id": "m",
            "traces": [
                {
                    "benchmark_item_id": item0["benchmark_item_id"],
                    "response_text": "",
                    "error_message": "HTTP 502 from https://api.example.com/v1?api_key=supersecret12345",
                }
            ],
        },
    )
    assert err_res.status_code == 200
    run = err_res.json()["run"]
    assert run["status"] == "completed_with_errors"
    assert run["error_count"] == 1
    assert run["code_eval_pass_count"] == 0
    assert "supersecret12345" not in (run["first_error"] or "")
    assert "api_key=***" in (run["first_error"] or "")
