"""Server-side blinding: no identity side channels before reveal, no grading after reveal (NeonJudge-xn1.3)."""

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.database import Base, get_db
from app.db.models import LLMResponse
from app.main import app

HIDDEN_FIELDS = (
    "model_id",
    "model_provider",
    "prompt_mode",
    "board_rep",
    "framing_mode",
    "tokens_per_sec",
    "cost_usd",
    "latency_ms",
    "response_id",
    "rendered_prompt_text",
    "rendered_image_url",
    "thinking_trace",
)


def _client_and_db(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'blind.db'}", connect_args={"check_same_thread": False})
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


def _seed(tmp_path, reveal_policy="per_position", blind_mode=True):
    client, TestSession = _client_and_db(tmp_path)
    bm_id = client.post("/api/seed-demo").json()["benchmark_id"]

    # Give every response the side channels a real run produces.
    with TestSession() as db:
        for resp in db.query(LLMResponse).all():
            resp.thinking_trace = "<reasoning only a thinking model emits>"
            resp.rendered_image_path = "/tmp/renders/board_123.png"
            resp.error_message = "Anthropic API key is not configured."
        db.commit()

    sess_id = client.post(
        "/api/reviews/sessions",
        json={"benchmark_id": bm_id, "name": "S", "blind_mode": blind_mode, "reveal_policy": reveal_policy},
    ).json()["id"]
    return client, sess_id


def _items(client, sess_id):
    return client.get(f"/api/reviews/sessions/{sess_id}").json()["items"]


def test_unrevealed_reviews_carry_no_identity_side_channels(tmp_path):
    client, sess_id = _seed(tmp_path)
    block = _items(client, sess_id)[0]
    assert block["revealed"] is False
    for rev in block["reviews"]:
        for field in HIDDEN_FIELDS:
            assert rev[field] is None, field
        # Reviewer still learns that the call failed, but not which provider failed.
        assert rev["error_message"] == "Provider error (details hidden until reveal)."

    client.post(f"/api/reviews/sessions/{sess_id}/items/{block['item']['id']}/reveal")
    revealed = _items(client, sess_id)[0]
    assert revealed["revealed"] is True
    for rev in revealed["reviews"]:
        assert rev["model_id"]
        assert rev["response_id"]
        assert "SYSTEM:" in rev["rendered_prompt_text"]
        assert rev["rendered_image_url"] == "/api/experiments/renders/board_123.png"
        assert rev["thinking_trace"]
        assert rev["error_message"] == "Anthropic API key is not configured."


def test_patch_response_is_also_blinded(tmp_path):
    client, sess_id = _seed(tmp_path)
    rev = _items(client, sess_id)[0]["reviews"][0]
    patched = client.patch(f"/api/reviews/{rev['review_id']}", json={"verdict": "pass"}).json()
    for field in HIDDEN_FIELDS:
        assert patched[field] is None, field


def test_grading_locks_after_per_position_reveal(tmp_path):
    client, sess_id = _seed(tmp_path)
    block = _items(client, sess_id)[0]
    rid = block["reviews"][0]["review_id"]
    item_id = block["item"]["id"]
    fm_id = client.get(f"/api/reviews/sessions/{sess_id}").json()["failure_modes"][0]["id"]

    assert client.patch(f"/api/reviews/{rid}", json={"verdict": "fail"}).status_code == 200
    client.post(f"/api/reviews/sessions/{sess_id}/items/{item_id}/reveal")

    for payload in ({"verdict": "pass"}, {"verdict": ""}, {"checked_concepts": ["c1"]}, {"rank_order": 1}):
        r = client.patch(f"/api/reviews/{rid}", json=payload)
        assert r.status_code == 409, payload
    ranked = client.post(
        f"/api/reviews/sessions/{sess_id}/items/{item_id}/rank",
        json={"rankings": [{"review_id": rid, "rank_order": 1}]},
    )
    assert ranked.status_code == 409

    # Error-analysis fields stay editable for open/axial coding after reveal.
    ok = client.patch(
        f"/api/reviews/{rid}",
        json={"open_coding_note": "post-reveal note", "failure_mode_ids": [fm_id], "non_model_issue": True},
    )
    assert ok.status_code == 200
    assert ok.json()["verdict"] == "fail"

    # Unrevealed positions remain gradable.
    other = _items(client, sess_id)[1]["reviews"][0]["review_id"]
    assert client.patch(f"/api/reviews/{other}", json={"verdict": "pass"}).status_code == 200


def test_grading_locks_after_strict_blind_finalize(tmp_path):
    client, sess_id = _seed(tmp_path, reveal_policy="strict_blind")
    rid = _items(client, sess_id)[0]["reviews"][0]["review_id"]
    assert client.patch(f"/api/reviews/{rid}", json={"verdict": "pass"}).status_code == 200
    client.post(f"/api/reviews/sessions/{sess_id}/finalize")
    assert client.patch(f"/api/reviews/{rid}", json={"verdict": "fail"}).status_code == 409


def test_unblinded_session_is_never_locked(tmp_path):
    client, sess_id = _seed(tmp_path, blind_mode=False)
    rev = _items(client, sess_id)[0]["reviews"][0]
    assert rev["model_id"]
    assert client.patch(f"/api/reviews/{rev['review_id']}", json={"verdict": "pass"}).status_code == 200
    assert client.patch(f"/api/reviews/{rev['review_id']}", json={"verdict": "fail"}).status_code == 200


def test_open_blind_session_leaks_no_identity_through_analytics_judges_or_exports(tmp_path):
    """NeonJudge-xn1.18: nothing outside the review payload pairs grades with models before finalize."""
    import json

    from app.db.models import ExperimentRun

    client, sess_id = _seed(tmp_path, reveal_policy="strict_blind")
    reviews = [r for blk in _items(client, sess_id) for r in blk["reviews"]]
    for r in reviews:
        client.patch(f"/api/reviews/{r['review_id']}", json={"verdict": "fail" if not r["code_eval_passed"] else "pass"})
    judge = client.post(
        "/api/judges/run",
        json={"session_id": sess_id, "judge_provider": "mock", "judge_model_id": "mock-binary-judge", "labeled_only": True},
    )
    assert judge.status_code == 200

    db = app.dependency_overrides[get_db]().__next__()
    identities = {s for run in db.query(ExperimentRun).all() for s in (run.model_id, run.model_provider)}
    db.close()
    assert identities

    def leaked(payload) -> set:
        # judge_provider / judge_model_id name the judge, not the evaluated model (both "mock" here).
        strip = lambda p: {k: v for k, v in p.items() if not k.startswith("judge_")}  # noqa: E731
        payload = [strip(p) for p in payload] if isinstance(payload, list) else strip(payload)
        dumped = json.dumps(payload)
        return {s for s in identities if f'"{s}"' in dumped}

    analytics = client.get(f"/api/analytics/session/{sess_id}").json()
    assert analytics["identities_hidden"] is True
    assert analytics["labeled_traces"] == len(reviews)
    assert analytics["leaderboard"] == [] and analytics["archetype_matrix"] == []
    assert leaked(analytics) == set()
    assert analytics["prompt_version_ablation"] == []
    assert '"prompt_label"' not in json.dumps(analytics)
    assert leaked(judge.json()) == set()
    assert leaked(client.get(f"/api/judges/session/{sess_id}").json()) == set()
    for fmt in ("json", "csv", "narrative.md"):
        resp = client.get(f"/api/export/session/{sess_id}/{fmt}")
        assert resp.status_code == 403 and "finalized" in resp.json()["detail"]

    # Finalized: everything is back, unchanged.
    assert client.post(f"/api/reviews/sessions/{sess_id}/finalize").status_code == 200
    analytics = client.get(f"/api/analytics/session/{sess_id}").json()
    assert analytics["identities_hidden"] is False and analytics["leaderboard"]
    assert leaked(analytics) and leaked(client.get(f"/api/judges/session/{sess_id}").json())
    for fmt in ("json", "csv", "narrative.md"):
        assert client.get(f"/api/export/session/{sess_id}/{fmt}").status_code == 200


def test_unblinded_session_analytics_and_exports_are_never_locked(tmp_path):
    client, sess_id = _seed(tmp_path, blind_mode=False)
    analytics = client.get(f"/api/analytics/session/{sess_id}").json()
    assert analytics["identities_hidden"] is False and analytics["leaderboard"]
    assert client.get(f"/api/export/session/{sess_id}/csv").status_code == 200


def test_review_session_can_filter_specific_run_ids(tmp_path):
    """NeonJudge-efz: optional run_ids limits a ReviewSession to selected runs only."""
    client, _ = _seed(tmp_path)
    benchmarks = client.get("/api/benchmarks").json()
    bm_id = benchmarks[0]["id"]
    runs = client.get(f"/api/experiments/runs?benchmark_id={bm_id}").json()
    assert len(runs) >= 2
    chosen_id = runs[0]["id"]

    # Empty run_ids or unmatched run_ids reject cleanly with 422, leaving no session behind
    sessions_before = len(client.get(f"/api/reviews/sessions?benchmark_id={bm_id}").json())
    assert client.post("/api/reviews/sessions", json={"benchmark_id": bm_id, "run_ids": []}).status_code == 422
    assert client.post("/api/reviews/sessions", json={"benchmark_id": bm_id, "run_ids": [999999]}).status_code == 422
    assert len(client.get(f"/api/reviews/sessions?benchmark_id={bm_id}").json()) == sessions_before

    created = client.post(
        "/api/reviews/sessions",
        json={"benchmark_id": bm_id, "name": "Filtered 1-Run Blind", "blind_mode": True, "run_ids": [chosen_id]},
    )
    assert created.status_code == 200
    sess_id = created.json()["id"]
    items = _items(client, sess_id)
    assert items and all(len(blk["reviews"]) == 1 for blk in items)
    # Still blinded before reveal
    assert items[0]["reviews"][0]["model_id"] is None


PAIRABLE_RUN_FIELDS = ("error_count", "first_error", "code_eval_pass_count")


def _seed_one_errored_response(tmp_path, blind_mode=True):
    """Demo seed where exactly one response of one run has a provider error (GitHub #42)."""
    client, TestSession = _client_and_db(tmp_path)
    seed = client.post("/api/seed-demo").json()
    bm_id = seed["benchmark_id"]
    # The demo opens a blind session of its own; close it so only this test's session counts.
    assert client.post(f"/api/reviews/sessions/{seed['session_id']}/finalize").status_code == 200
    with TestSession() as db:
        errored = db.query(LLMResponse).order_by(LLMResponse.id.desc()).first()
        errored.error_message = "HTTP 503 upstream overloaded"
        errored_run_id = errored.run_id
        db.commit()
    sess_id = client.post(
        "/api/reviews/sessions",
        json={"benchmark_id": bm_id, "name": "S", "blind_mode": blind_mode, "reveal_policy": "strict_blind"},
    ).json()["id"]
    return client, bm_id, sess_id, errored_run_id


def test_run_list_hides_review_pairable_aggregates_while_a_blind_session_is_open(tmp_path):
    try:
        client, bm_id, sess_id, errored_run_id = _seed_one_errored_response(tmp_path)
        # The review payload says one blinded response had a provider error...
        notices = [r for blk in _items(client, sess_id) for r in blk["reviews"] if r["error_message"]]
        assert len(notices) == 1 and notices[0]["model_id"] is None

        # ...so per-run error and pass counts must not say which model it was.
        for url in ("/api/experiments/runs", f"/api/experiments/runs?benchmark_id={bm_id}"):
            runs = client.get(url).json()
            assert runs
            for run in runs:
                assert run["aggregates_hidden"] is True
                assert all(run[field] is None for field in PAIRABLE_RUN_FIELDS), run
                assert run["response_count"] > 0  # progress stays visible
            assert "HTTP 503" not in str(runs)

        # Finalized: the counts come back.
        assert client.post(f"/api/reviews/sessions/{sess_id}/finalize").status_code == 200
        runs = {r["id"]: r for r in client.get("/api/experiments/runs").json()}
        assert runs[errored_run_id]["aggregates_hidden"] is False
        assert runs[errored_run_id]["error_count"] == 1
        assert runs[errored_run_id]["first_error"] == "HTTP 503 upstream overloaded"
        assert all(r["code_eval_pass_count"] is not None for r in runs.values())
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_run_list_aggregates_stay_visible_without_an_open_blind_session(tmp_path):
    try:
        client, _, _, errored_run_id = _seed_one_errored_response(tmp_path, blind_mode=False)
        runs = {r["id"]: r for r in client.get("/api/experiments/runs").json()}
        assert runs[errored_run_id]["aggregates_hidden"] is False
        assert runs[errored_run_id]["error_count"] == 1
    finally:
        app.dependency_overrides.pop(get_db, None)
