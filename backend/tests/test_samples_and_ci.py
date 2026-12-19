"""Repeated samples per item and 95% confidence intervals on pass rates (NeonJudge-xn1.13)."""

import asyncio

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.db.database import Base, add_missing_columns, get_db
from app.db.models import LLMResponse
from app.db.schemas import ExperimentLaunchRequest, ModelSpec
from app.evals.metrics import rate_ci, wilson_interval
from app.main import app
from app.runners import orchestrator


def test_wilson_interval_matches_reference_values():
    assert wilson_interval(8, 10) == [49.0, 94.3]
    assert wilson_interval(0, 10) == [0.0, 27.8]
    assert wilson_interval(10, 10) == [72.2, 100.0]
    assert wilson_interval(0, 0) is None


def test_rate_ci_is_plain_wilson_with_one_sample_per_item():
    assert rate_ci([(1, 1)] * 8 + [(0, 1)] * 2) == wilson_interval(8, 10)
    assert rate_ci([]) is None


def test_correlated_repeats_do_not_shrink_the_interval():
    # Each position either always passes or always fails: 30 responses carry the information of 10.
    clustered = rate_ci([(3, 3)] * 8 + [(0, 3)] * 2)
    by_position = wilson_interval(8, 10)
    naive = wilson_interval(24, 30)
    assert clustered[1] - clustered[0] >= by_position[1] - by_position[0]
    assert clustered[1] - clustered[0] > naive[1] - naive[0] + 10
    # No spread at all: count positions, not samples.
    assert rate_ci([(3, 3)] * 10) == wilson_interval(10, 10)


def test_varying_repeats_narrow_the_interval_down_to_the_pooled_bound():
    tallies = [(2, 3), (3, 3), (2, 3), (3, 3), (1, 3), (2, 3), (3, 3), (2, 3), (2, 3), (2, 3)]
    ci = rate_ci(tallies)
    assert ci == wilson_interval(22, 30)
    by_position = wilson_interval(22 / 3, 10)
    assert ci[1] - ci[0] < by_position[1] - by_position[0]


def test_older_databases_gain_the_sample_index_column(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE llm_responses (id INTEGER PRIMARY KEY, run_id INTEGER)"))
        conn.execute(text("INSERT INTO llm_responses (id, run_id) VALUES (1, 1)"))
    assert add_missing_columns(eng) == ["llm_responses.sample_index"]
    assert add_missing_columns(eng) == []  # idempotent
    with eng.begin() as conn:
        assert conn.execute(text("SELECT sample_index FROM llm_responses")).scalar() == 0


def test_runs_with_samples_store_each_repeat_and_analytics_report_cis(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'samples.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=eng)

    def override_get_db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        client = TestClient(app)
        bm_id = client.post("/api/seed-demo").json()["benchmark_id"]
        req = ExperimentLaunchRequest(
            benchmark_id=bm_id, models=[ModelSpec(provider="mock", model_id="demo-elite-claude")], n_samples=3
        )
        with factory() as db:
            run_id = orchestrator.create_runs(db, req)[0].id
        assert asyncio.run(orchestrator.process_run(factory, run_id)) == "completed"

        with factory() as db:
            rows = db.query(LLMResponse).filter(LLMResponse.run_id == run_id).all()
            pairs = sorted((r.benchmark_item_id, r.sample_index) for r in rows)
        assert len(pairs) == len(set(pairs)) == 9
        assert sorted({s for _, s in pairs}) == [0, 1, 2]

        run = next(r for r in client.get(f"/api/experiments/runs?benchmark_id={bm_id}").json() if r["id"] == run_id)
        assert run["n_samples"] == 3 and run["expected_responses"] == run["response_count"] == 9

        # A non-blind session over every response: 3 seeded demo runs + 3 samples of the new run per item.
        sid = client.post(
            "/api/reviews/sessions", json={"benchmark_id": bm_id, "name": "samples", "blind_mode": False}
        ).json()["id"]
        session = client.get(f"/api/reviews/sessions/{sid}").json()
        assert all(len(block["reviews"]) == 6 for block in session["items"])
        for block in session["items"]:
            for rev in block["reviews"]:
                client.patch(f"/api/reviews/{rev['review_id']}", json={"verdict": "pass"})

        analytics = client.get(f"/api/analytics/session/{sid}").json()
        row = next(r for r in analytics["leaderboard"] if r["model_id"] == "demo-elite-claude")
        assert row["items"] == 3 and row["samples_per_item"] == 3.0 and row["labeled"] == 9
        assert row["human_pass_rate"] == 100.0
        # All repeats agree, so the interval counts the 3 positions, not the 9 responses.
        assert row["ci"]["human_pass_rate"] == wilson_interval(3, 3)
        assert set(row["ci"]) == {"human_pass_rate", "code_eval_pass_rate", "blocker_pass_all_rate", "full_pass_all_rate"}
        assert all("ci" in r for r in analytics["representation_ablation"] + analytics["prompt_mode_ablation"])
        assert all("ci" in m for a in analytics["archetype_matrix"] for m in a["models"])
    finally:
        app.dependency_overrides.clear()
