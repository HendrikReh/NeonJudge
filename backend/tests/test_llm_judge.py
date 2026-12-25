"""Unit and API tests for binary LLM-as-Judge evaluator and TPR/TNR validation."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.database import Base, get_db
from app.db.models import ReviewSession
from app.engine.board import BoardState
from app.evals.llm_judge import (
    build_judge_user_prompt,
    format_cube_stakes,
    format_reply_facts,
    parse_judge_json,
    select_train_few_shot_examples,
)
from app.main import app
from app.runners import registry
from app.runners.base import LLMCallResult


def _make_test_client(tmp_path):
    db_file = tmp_path / "test_judge.db"
    eng = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=eng)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app), TestSession


def test_parse_judge_json_variants():
    v, r = parse_judge_json('{"verdict": "PASS", "reasoning": "Accurate board reading."}')
    assert v == "pass"
    assert "Accurate" in r

    v, r = parse_judge_json('```json\n{"verdict": "FAIL", "reasoning": "Hallucinated 7-point prime."}\n```')
    assert v == "fail"
    assert "7-point prime" in r

    v, r = parse_judge_json('Note {context}: Here is my verdict:\n{"verdict": "FAIL", "reasoning": "Wrong pips."}')
    assert v == "fail"
    assert "Wrong pips" in r

    v, r = parse_judge_json("Verdict: PASS - solid explanation.")
    assert v == "pass"

    v, r = parse_judge_json("   ")
    assert v is None
    assert "empty" in r.lower()

    v, r = parse_judge_json("I am unsure about this position.")
    assert v is None
    assert "unparseable" in r.lower()


def test_train_only_few_shot_anti_leakage_and_mock_judge_api(tmp_path):
    client, TestSession = _make_test_client(tmp_path)
    try:
        seed = client.post("/api/seed-demo").json()
        sess_id = seed["session_id"]
        sess = client.get(f"/api/reviews/sessions/{sess_id}").json()
        fm_id = sess["failure_modes"][0]["id"]

        # Assign distinct splits to the 3 demo benchmark items: train, dev, test
        split_order = ["train", "dev", "test"]
        for idx, blk in enumerate(sess["items"]):
            item_id = blk["item"]["id"]
            split = split_order[idx]
            r = client.patch(f"/api/benchmarks/items/{item_id}", json={"dataset_split": split})
            assert r.status_code == 200

        # Label all 9 traces with split-tagged notes so we can assert zero dev/test leakage
        sess = client.get(f"/api/reviews/sessions/{sess_id}").json()
        for blk in sess["items"]:
            split = blk["item"]["dataset_split"]
            for rev in blk["reviews"]:
                is_fail = not rev["code_eval_passed"]
                client.patch(
                    f"/api/reviews/{rev['review_id']}",
                    json={
                        "verdict": "fail" if is_fail else "pass",
                        "open_coding_note": f"SPLIT_MARKER_{split.upper()} review {rev['review_id']}",
                        "failure_mode_ids": [fm_id] if is_fail else [],
                    },
                )

        # Verify select_train_few_shot_examples strictly draws ONLY from train split
        db = TestSession()
        try:
            orm_sess = db.query(ReviewSession).filter(ReviewSession.id == sess_id).first()
            examples = select_train_few_shot_examples(orm_sess, failure_mode_id=None, max_examples=6)
            assert len(examples) == 3  # 1 train item x 3 mock models
            assert all("SPLIT_MARKER_TRAIN" in ex["human_note"] for ex in examples)
            assert not any("SPLIT_MARKER_DEV" in ex["human_note"] for ex in examples)
            assert not any("SPLIT_MARKER_TEST" in ex["human_note"] for ex in examples)
        finally:
            db.close()

        # Verify default prompt endpoint (overall + failure-mode specific)
        dp_overall = client.get("/api/judges/default-prompt").json()
        assert "verdict" in dp_overall["prompt_template"]
        dp_fm = client.get(f"/api/judges/default-prompt?failure_mode_id={fm_id}").json()
        assert sess["failure_modes"][0]["code"] in dp_fm["prompt_template"]

        # Run mock LLM-as-Judge on train + dev (holding out test)
        run_resp = client.post(
            "/api/judges/run",
            json={
                "session_id": sess_id,
                "judge_provider": "mock",
                "judge_model_id": "mock-binary-judge",
                "few_shot_count": 4,
                "target_splits": ["train", "dev"],
                "labeled_only": True,
            },
        )
        assert run_resp.status_code == 200
        jr = run_resp.json()
        assert jr["status"] == "completed"
        assert jr["few_shot_count"] == 3
        # All 3 train reviews were the few-shot examples, so only the 3 dev reviews are judged (test held out).
        assert jr["total_judged"] == 3
        assert jr["validation"]["train"]["tp"] + jr["validation"]["train"]["tn"] == 0
        assert jr["validation"]["test"]["tp"] == 0
        assert jr["validation"]["test"]["tn"] == 0
        assert jr["validation"]["test"]["tpr"] is None
        assert jr["validation"]["dev"]["tpr"] is not None
        assert jr["validation"]["all"]["tpr"] >= 0.0
        assert jr["combined_validation"]["all"]["tpr"] == 100.0
        assert jr["combined_validation"]["all"]["tnr"] == 100.0

        # Open blind session: judge results carry no model identity
        assert all("model_id" not in row for row in jr["verdicts"])
        listed = client.get(f"/api/judges/session/{sess_id}").json()
        assert len(listed) == 1
        assert listed[0]["id"] == jr["id"]
        assert all("model_id" not in row for row in listed[0]["verdicts"])

        # Exports carry identities, so they need the blind session finalized
        assert client.get(f"/api/export/session/{sess_id}/json").status_code == 403
        assert client.post(f"/api/reviews/sessions/{sess_id}/finalize").status_code == 200
        listed = client.get(f"/api/judges/session/{sess_id}").json()
        assert all(row["model_id"] for row in listed[0]["verdicts"])

        # Verify Narrative Markdown, JSON, and CSV exports include LLM-as-Judge TPR/TNR & verdicts
        md_resp = client.get(f"/api/export/session/{sess_id}/narrative.md")
        assert md_resp.status_code == 200
        assert "Binary LLM-as-Judge Validation" in md_resp.text
        assert "mock-binary-judge" in md_resp.text
        assert "Combined (Code + Judge, All)" in md_resp.text

        json_resp = client.get(f"/api/export/session/{sess_id}/json")
        assert json_resp.status_code == 200
        assert len(json_resp.json()["judge_runs"]) == 1

        csv_resp = client.get(f"/api/export/session/{sess_id}/csv")
        assert csv_resp.status_code == 200
        assert "latest_judge_verdict,latest_judge_model,latest_judge_reasoning" in csv_resp.text
        assert "mock-binary-judge" in csv_resp.text

        # Delete judge run
        deleted = client.delete(f"/api/judges/{jr['id']}")
        assert deleted.status_code == 200
        assert client.get(f"/api/judges/session/{sess_id}").json() == []
    finally:
        app.dependency_overrides.clear()


def test_omlx_judge_confusion_matrix_tpr_tnr_and_disagreements(tmp_path, monkeypatch):
    client, _ = _make_test_client(tmp_path)
    try:
        seed = client.post("/api/seed-demo").json()
        sess_id = seed["session_id"]
        sess = client.get(f"/api/reviews/sessions/{sess_id}").json()
        fm_id = sess["failure_modes"][0]["id"]

        # Put all 3 items on `dev` except first on `train`, and label 4 exact human outcomes on dev:
        # We have 3 items x 3 reviews = 9 reviews. Put item 0 on train, items 1 & 2 on dev (6 dev reviews).
        client.patch(f"/api/benchmarks/items/{sess['items'][0]['item']['id']}", json={"dataset_split": "train"})
        client.patch(f"/api/benchmarks/items/{sess['items'][1]['item']['id']}", json={"dataset_split": "dev"})
        client.patch(f"/api/benchmarks/items/{sess['items'][2]['item']['id']}", json={"dataset_split": "dev"})

        sess = client.get(f"/api/reviews/sessions/{sess_id}").json()
        # Label train item reviews
        for rev in sess["items"][0]["reviews"]:
            client.patch(
                f"/api/reviews/{rev['review_id']}",
                json={
                    "verdict": "fail" if not rev["code_eval_passed"] else "pass",
                    "open_coding_note": "TRAIN_ONLY_NOTE",
                    "failure_mode_ids": [fm_id] if not rev["code_eval_passed"] else [],
                },
            )

        # Label 4 dev reviews explicitly: [fail+fm, fail+fm, pass, pass]
        dev_reviews = sess["items"][1]["reviews"] + sess["items"][2]["reviews"]
        # First 2 dev reviews -> human FAIL with fm_id; next 2 -> human PASS; last 2 -> unlabeled
        for idx, rev in enumerate(dev_reviews[:4]):
            is_fail = idx < 2
            client.patch(
                f"/api/reviews/{rev['review_id']}",
                json={
                    "verdict": "fail" if is_fail else "pass",
                    "open_coding_note": f"DEV_NOTE_{idx}",
                    "failure_mode_ids": [fm_id] if is_fail else [],
                },
            )

        # Stub oMLX call to produce exact [FAIL (TP), PASS (FN), FAIL (FP), PASS (TN)] on the 4 labeled dev reviews
        scripted_verdicts = ["FAIL", "PASS", "FAIL", "PASS"]
        seen_prompts = []

        async def fake_openai_compatible(**kwargs):
            seen_prompts.append(kwargs["user_prompt"])
            verdict = scripted_verdicts[len(seen_prompts) - 1]
            return LLMCallResult(
                response_text=f'{{"verdict": "{verdict}", "reasoning": "Scripted {verdict}"}}',
                latency_ms=42,
                tokens_per_sec=120.0,
                cost_usd=0.0,
            )

        # The judge reaches oMLX through the shared provider registry.
        monkeypatch.setattr(registry, "call_openai_compatible", fake_openai_compatible)

        resp = client.post(
            "/api/judges/run",
            json={
                "session_id": sess_id,
                "failure_mode_id": fm_id,
                "judge_provider": "omlx",
                "judge_model_id": "Qwen4-35B-A3B-4bit",
                "enable_thinking": False,
                "few_shot_count": 2,
                "target_splits": ["dev"],
                "labeled_only": True,
            },
        )
        assert resp.status_code == 200
        jr = resp.json()
        assert jr["status"] == "completed"
        assert jr["total_judged"] == 4
        assert jr["failure_mode_id"] == fm_id
        # Verify few-shot prompt only contains train examples, zero dev notes, and canonical board points
        assert len(seen_prompts) == 4
        for p in seen_prompts:
            assert "TRAIN_ONLY_NOTE" in p
            assert "DEV_NOTE_" not in p
            assert "Your Checkers (" in p
            assert "Opponent Checkers (" in p

        dev_cm = jr["validation"]["dev"]
        assert dev_cm["tp"] == 1
        assert dev_cm["fn"] == 1
        assert dev_cm["fp"] == 1
        assert dev_cm["tn"] == 1
        assert dev_cm["tpr"] == 50.0
        assert dev_cm["tnr"] == 50.0
        disagreement_types = sorted(d["type"] for d in dev_cm["disagreements"])
        assert disagreement_types == ["FN", "FP"]
    finally:
        app.dependency_overrides.clear()


def test_few_shot_examples_are_never_judged_or_scored(tmp_path):
    """A review shown to the judge with its human verdict must not count toward TPR/TNR (GitHub #41)."""
    client, TestSession = _make_test_client(tmp_path)
    try:
        sess_id = client.post("/api/seed-demo").json()["session_id"]
        sess = client.get(f"/api/reviews/sessions/{sess_id}").json()
        # Two train items (6 reviews) and one dev item; label everything.
        for blk, split in zip(sess["items"], ["train", "train", "dev"], strict=True):
            client.patch(f"/api/benchmarks/items/{blk['item']['id']}", json={"dataset_split": split})
            for rev in blk["reviews"]:
                client.patch(
                    f"/api/reviews/{rev['review_id']}",
                    json={"verdict": "pass" if rev["code_eval_passed"] else "fail", "open_coding_note": "note"},
                )

        with TestSession() as db:
            orm_sess = db.query(ReviewSession).filter(ReviewSession.id == sess_id).first()
            shown = {ex["review_id"] for ex in select_train_few_shot_examples(orm_sess, None, max_examples=2)}
        assert len(shown) == 2

        # Dashboard defaults: all splits, all reviews.
        jr = client.post(
            "/api/judges/run",
            json={"session_id": sess_id, "judge_provider": "mock", "judge_model_id": "m", "few_shot_count": 2},
        ).json()
        judged = {row["review_id"] for row in jr["verdicts"]}
        assert jr["few_shot_count"] == 2
        assert judged and not (judged & shown)
        assert jr["total_judged"] == 9 - len(shown)
        train = jr["validation"]["train"]
        assert train["tp"] + train["tn"] + train["fp"] + train["fn"] == 6 - len(shown)
    finally:
        app.dependency_overrides.clear()


def test_format_cube_stakes_12a_8cube_and_edge_cases():
    """Regression test for NeonJudge-8iu: 12-away/12-away 8-cube single does NOT win match, gammon DOES."""
    # 12a-12a with 8-cube owned by opponent (Run #38 Pos 9)
    stakes_8cube = format_cube_stakes(
        match_length=13, away_player=12, away_opp=12, cube_value=8, cube_owner=-1, crawford=False
    )
    assert "Cube 8 (owner: opponent)" in stakes_8cube
    assert "Single=8 pts, Gammon=16 pts, Backgammon=24 pts" in stakes_8cube
    assert "Player (12-away): single (8 pts < 12-away) does NOT win match (leaves 4-away)" in stakes_8cube
    assert "gammon (16 pts >= 12-away) WINS match" in stakes_8cube
    assert "Opponent (12-away): single (8 pts < 12-away) does NOT win match (leaves 4-away)" in stakes_8cube

    # Crawford 10-away vs 1-away
    stakes_craw = format_cube_stakes(
        match_length=13, away_player=10, away_opp=1, cube_value=1, cube_owner=0, crawford=True
    )
    assert "dead cube" in stakes_craw
    assert "Player (10-away): single leaves 9-away; gammon leaves 8-away" in stakes_craw
    assert "Opponent (1-away): single (1 pts >= 1-away) WINS match (losing a gammon costs zero extra)" in stakes_craw

    # DMP 1-away vs 1-away
    stakes_dmp = format_cube_stakes(
        match_length=7, away_player=1, away_opp=1, cube_value=1, cube_owner=0, crawford=False
    )
    assert "dead cube" in stakes_dmp
    assert "Player (1-away): single (1 pts >= 1-away) WINS match (gammons irrelevant)" in stakes_dmp

    # Borne-off checkers make opponent/player gammons IMPOSSIBLE
    pts = [0] * 26
    pts[1] = 10  # player has 5 borne off
    pts[24] = -8  # opponent has 7 borne off
    stakes_off = format_cube_stakes(
        match_length=13, away_player=9, away_opp=3, cube_value=2, cube_owner=-1, crawford=False, board=BoardState(points=pts)
    )
    assert "player gammon IMPOSSIBLE (opp already bore off 7)" in stakes_off
    assert "opponent gammon IMPOSSIBLE (player already bore off 5)" in stakes_off

    # Money game
    stakes_money = format_cube_stakes(match_length=0, away_player=0, away_opp=0, cube_value=2, cube_owner=1)
    assert "Money game: Single=2 pts, Gammon=4 pts, Backgammon=6 pts" in stakes_money
    assert "owner: player" in stakes_money


def test_judge_user_prompt_includes_authoritative_cube_stakes(tmp_path):
    client, TestSession = _make_test_client(tmp_path)
    try:
        sess_id = client.post("/api/seed-demo").json()["session_id"]
        with TestSession() as db:
            orm_sess = db.query(ReviewSession).filter(ReviewSession.id == sess_id).first()
            rev = orm_sess.reviews[0]
            pos = rev.response.benchmark_item.position
            pos.match_length = 13
            pos.away_player = 12
            pos.away_opp = 12
            pos.cube_value = 8
            pos.cube_owner = -1
            pos.crawford = False
            prompt = build_judge_user_prompt(rev, [])
            assert "- Cube & Match Stakes (authoritative):" in prompt
            assert "single (8 pts < 12-away) does NOT win match" in prompt
            assert "gammon (16 pts >= 12-away) WINS match" in prompt
    finally:
        app.dependency_overrides.clear()


def test_judge_grounding_keeps_plays_and_events_separate():
    board = BoardState.from_point_maps({p: 2 for p in range(1, 7)}, {23: 2}, opp_bar=1)
    facts = format_reply_facts(board, (6, 5), "6/off 6/1", "6/off 5/off")
    first, second = facts.split("After contrast")
    assert "After target" in first and "open entry faces [6]" in first
    assert "enter 11/36" in first and "dance 25/36" in first and "hit any blot 0/36" in first
    assert "open entry faces [5, 6]" in second and "your blots [5, 6]" in second
    assert "hit any blot 20/36" in second and "hit at least two 2/36" in second
    assert "you trail by 2 pips" in first


def test_judge_pip_lead_after_hit_and_no_speculation_on_incomplete_play():
    board = BoardState.from_point_maps({11: 1}, {6: 1, 24: 1})
    facts = format_reply_facts(board, (5, 4), "11/6* 6/2", "11/6*")
    assert "you lead by 24 pips" in facts
    assert "After contrast" not in facts
    assert not format_reply_facts(board, (5, 4), "11/6*", None)

def test_judge_rechecks_archives_without_mutating_or_retargeting_a_blind_choice(tmp_path):
    import json

    client, TestSession = _make_test_client(tmp_path)
    try:
        sess_id = client.post("/api/seed-demo").json()["session_id"]
        with TestSession() as db:
            rev = db.get(ReviewSession, sess_id).reviews[0]
            resp = rev.response
            item = resp.benchmark_item
            board = BoardState.from_point_maps({p: 2 for p in range(1, 7)}, {23: 2}, opp_bar=1)
            item.position.board_json = json.dumps({"points": board.points})
            item.position.candidates_json = "[]"
            item.position.dice = "6-5"
            item.target_move, item.contrast_move = "6/off 6/1", "6/off 5/off"
            archived = '{"checks":[{"id":"CODE_PIP_MATH_OK","passed":false,"details":"old flag"}]}'
            resp.code_eval_json, resp.code_eval_passed = archived, False
            resp.move_choice_json = '{"chosen":"6/off 5/off"}'
            resp.response_text = "MOVE: 6/off 5/off\nThe opponent dances on 25/36."
            prompt = build_judge_user_prompt(rev, [])
            assert "old flag" not in prompt and "CODE_TARGET_MENTIONED" not in prompt
            assert "CODE_DANCE_ROLLS_OK" in prompt and "expected 16/36" in prompt
            assert "After target" in prompt and "After contrast" in prompt
            assert "A legal hit need not be the best reply" in prompt
            targeted = build_judge_user_prompt(rev, [], overall=False)
            assert "After target" in targeted and "central coaching argument" not in targeted
            assert resp.code_eval_json == archived and not resp.code_eval_passed
    finally:
        app.dependency_overrides.clear()
