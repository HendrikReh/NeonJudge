"""Prompt Library: versioned, editable, deletable prompt templates that runs snapshot (NeonJudge-r8s)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.database import Base, get_db, seed_default_prompt
from app.db.models import ExperimentRun, PromptTemplate
from app.main import app
from app.prompts.templates import DEFAULT_PROMPT, PromptText, validate_prompt_text


@pytest.fixture()
def env(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'prompts.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    seed_default_prompt(eng)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=eng)

    def override_get_db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    benchmark_id = client.post("/api/seed-demo").json()["benchmark_id"]
    yield client, factory, benchmark_id
    app.dependency_overrides.clear()


def _text(**changes):
    return {**DEFAULT_PROMPT.to_dict(), **changes}


def test_validation_blocks_answer_leaks_and_missing_placeholders():
    errors = validate_prompt_text(PromptText.from_dict(_text(task_choose="MOVE: line please. Hint: {target_move}")))
    assert any("task_choose cannot use {target_move}" in e for e in errors)
    errors = validate_prompt_text(PromptText.from_dict(_text(task_contrast="Why is {target_move} best?")))
    assert any("must include {contrast_move}" in e for e in errors)
    errors = validate_prompt_text(PromptText.from_dict(_text(task_choose="Pick a play and explain.")))
    assert any("MOVE:" in e for e in errors)
    errors = validate_prompt_text(PromptText.from_dict(_text(system_prompt="  ")))
    assert "system_prompt is empty" in errors


def test_seeded_default_matches_built_in(env):
    client, _, _ = env
    prompts = client.get("/api/prompts").json()
    assert [p["label"] for p in prompts] == ["Default v1"]
    assert {k: prompts[0][k] for k in PromptText.field_names()} == client.get("/api/prompts/built-in").json()


def test_editing_saves_new_versions_and_names_are_unique(env):
    client, _, _ = env
    created = client.post("/api/prompts", json={"name": "Coach", **_text(system_prompt="You are a patient coach.")})
    assert created.status_code == 200 and created.json()["version"] == 1
    assert client.post("/api/prompts", json={"name": "Coach", **_text()}).status_code == 409

    v2 = client.post(f"/api/prompts/{created.json()['id']}/versions", json={**_text(system_prompt="Be terse."), "notes": "shorter"})
    assert v2.json()["label"] == "Coach v2" and v2.json()["notes"] == "shorter"
    # Version 1 is unchanged: versions are immutable.
    v1 = next(p for p in client.get("/api/prompts").json() if p["id"] == created.json()["id"])
    assert v1["system_prompt"] == "You are a patient coach."

    bad = client.post(f"/api/prompts/{created.json()['id']}/versions", json=_text(task_single="Explain the play."))
    assert bad.status_code == 422 and "{target_move}" in bad.json()["detail"]


def test_delete_one_version_or_all(env):
    client, _, _ = env
    v1 = client.post("/api/prompts", json={"name": "Coach", **_text()}).json()
    v2 = client.post(f"/api/prompts/{v1['id']}/versions", json=_text()).json()
    client.post(f"/api/prompts/{v2['id']}/versions", json=_text())

    assert client.delete(f"/api/prompts/{v2['id']}").json() == {"deleted": 1}
    assert [p["version"] for p in client.get("/api/prompts").json() if p["name"] == "Coach"] == [3, 1]
    # A new version continues after the highest remaining one.
    assert client.post(f"/api/prompts/{v1['id']}/versions", json=_text()).json()["version"] == 4

    assert client.delete(f"/api/prompts/{v1['id']}?all_versions=true").json() == {"deleted": 3}
    assert [p["name"] for p in client.get("/api/prompts").json()] == ["Default"]
    assert client.delete("/api/prompts/9999").status_code == 404


def test_runs_use_and_keep_their_prompt_version(env):
    client, factory, benchmark_id = env
    custom = client.post(
        "/api/prompts",
        json={"name": "Coach", **_text(system_prompt="You are a patient club coach.", task_contrast="Compare {target_move} with {contrast_move}.", task_single="Explain {target_move}.")},
    ).json()
    default_id = next(p["id"] for p in client.get("/api/prompts").json() if p["name"] == "Default")

    res = client.post(
        "/api/experiments/run",
        json={
            "benchmark_id": benchmark_id,
            "models": [{"provider": "mock", "model_id": "demo-elite-claude"}],
            "prompt_template_ids": [default_id, custom["id"]],
        },
    )
    runs = res.json()["runs"]
    assert sorted(r["prompt_label"] for r in runs) == ["Coach v1", "Default v1"]

    custom_run_id = next(r["id"] for r in runs if r["prompt_label"] == "Coach v1")
    # Deleting the template afterwards leaves the run's copy intact.
    client.delete(f"/api/prompts/{custom['id']}?all_versions=true")
    with factory() as db:
        run = db.get(ExperimentRun, custom_run_id)
        assert run.prompt_label == "Coach v1"
        assert run.responses and all("You are a patient club coach." in r.rendered_prompt_text for r in run.responses)
        assert db.query(PromptTemplate).filter(PromptTemplate.name == "Coach").count() == 0

    missing = client.post(
        "/api/experiments/run",
        json={"benchmark_id": benchmark_id, "models": [{"provider": "mock", "model_id": "m"}], "prompt_template_ids": [custom["id"]]},
    )
    assert missing.status_code == 400 and "does not exist" in missing.json()["detail"]


def test_runs_without_a_chosen_prompt_use_the_built_in_wording(env):
    client, _, benchmark_id = env
    run = client.post(
        "/api/experiments/run",
        json={"benchmark_id": benchmark_id, "models": [{"provider": "mock", "model_id": "demo-elite-claude"}]},
    ).json()["runs"][0]
    assert run["prompt_label"] == "built-in"
