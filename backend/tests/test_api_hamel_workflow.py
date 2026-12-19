"""End-to-end API tests verifying Hamel Evals FAQ workflow: blinding, strict lock, binary Pass/Fail, Axial Coding, Pass-All, TPR/TNR, and Narrative export."""

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.database import Base, get_db
from app.main import app


def _make_test_client(tmp_path):
    db_file = tmp_path / "test_eval.db"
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
    return TestClient(app)


def test_full_hamel_workflow_blinding_axial_coding_and_tpr_tnr(tmp_path):
    client = _make_test_client(tmp_path)

    # 1. Seed demo workspace (3 positions x 3 mock models = 9 traces)
    seed = client.post("/api/seed-demo").json()
    bm_id = seed["benchmark_id"]
    sess_id = seed["session_id"]
    assert seed["total_traces"] == 9

    # 2. Fetch blinded session -> verify model_id/provider are stripped server-side
    sess = client.get(f"/api/reviews/sessions/{sess_id}").json()
    assert sess["total_traces"] == 9
    first_item = sess["items"][0]
    assert first_item["revealed"] is False
    for rev in first_item["reviews"]:
        assert rev["model_id"] is None
        assert rev["model_provider"] is None

    # 3. Label traces (binary pass/fail + open coding notes)
    for blk in sess["items"]:
        for rev in blk["reviews"]:
            if not rev["code_eval_passed"]:
                client.patch(
                    f"/api/reviews/{rev['review_id']}",
                    json={
                        "verdict": "fail",
                        "open_coding_note": "Hallucinated zero blots and suggested illegal blocked move.",
                        "failure_mode_ids": [sess["failure_modes"][0]["id"]],
                    },
                )
            else:
                client.patch(
                    f"/api/reviews/{rev['review_id']}",
                    json={
                        "verdict": "pass",
                        "open_coding_note": "Accurate board reading and solid contrast.",
                    },
                )

    # 4. Axial Coding: suggest clusters from Open Coding notes
    clusters = client.post(f"/api/taxonomy/{bm_id}/suggest-clusters").json()
    assert len(clusters["suggestions"]) >= 1

    # 5. Reveal position 1 -> identities now visible
    rev_resp = client.post(f"/api/reviews/sessions/{sess_id}/items/{first_item['item']['id']}/reveal")
    assert rev_resp.status_code == 200
    sess_after = client.get(f"/api/reviews/sessions/{sess_id}").json()
    assert sess_after["items"][0]["revealed"] is True
    assert all(r["model_id"] is not None for r in sess_after["items"][0]["reviews"])

    # 6. Strict Blind session must forbid per-position reveal until finalized
    strict = client.post(
        "/api/reviews/sessions",
        json={"benchmark_id": bm_id, "name": "Strict Session", "blind_mode": True, "reveal_policy": "strict_blind"},
    ).json()
    strict_id = strict["id"]
    blocked = client.post(f"/api/reviews/sessions/{strict_id}/items/{first_item['item']['id']}/reveal")
    assert blocked.status_code == 403
    fin = client.post(f"/api/reviews/sessions/{strict_id}/finalize")
    assert fin.status_code == 200

    # 7. Analytics: model-free while the blind session is open, full after finalize
    open_analytics = client.get(f"/api/analytics/session/{sess_id}").json()
    assert open_analytics["identities_hidden"] is True
    assert open_analytics["leaderboard"] == []
    assert open_analytics["evaluator_validation"]["all"]["tpr"] == 100.0
    assert client.get(f"/api/export/session/{sess_id}/csv").status_code == 403
    assert client.post(f"/api/reviews/sessions/{sess_id}/finalize").status_code == 200

    analytics = client.get(f"/api/analytics/session/{sess_id}").json()
    assert analytics["identities_hidden"] is False
    assert analytics["labeled_traces"] == 9
    assert len(analytics["leaderboard"]) == 3
    all_val = analytics["evaluator_validation"]["all"]
    assert all_val["tpr"] == 100.0
    assert all_val["tnr"] == 100.0

    # 8. Exports: Narrative Markdown, JSON, CSV
    md = client.get(f"/api/export/session/{sess_id}/narrative.md")
    assert md.status_code == 200
    assert "Pass-All Leaderboard" in md.text
    assert "TPR (Failure Recall)" in md.text

    csv_r = client.get(f"/api/export/session/{sess_id}/csv")
    assert csv_r.status_code == 200
    assert "open_coding_note" in csv_r.text

    app.dependency_overrides.clear()
