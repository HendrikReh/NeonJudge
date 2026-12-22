"""Tests for the sanitized Databricks capstone exporter script."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.database import Base
from app.db.models import (
    Benchmark,
    BenchmarkItem,
    ExperimentRun,
    FailureMode,
    LLMJudgeRun,
    LLMJudgeVerdict,
    LLMResponse,
    Match,
    Position,
    InlineAnnotation,
    ResponseReview,
    ReviewSession,
)
from app.engine.board import BoardState

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "scripts"))

from export_databricks_capstone import (  # noqa: E402
    PlayerAnonymizer,
    export_databricks_capstone,
    sanitize_json_obj,
)


def _build_fixture_db(db_path: Path) -> None:
    engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)

    with SessionLocal() as db:
        match = Match(
            filename="AliceReal - BobReal 13pt Backgammon Studio.xg",
            format="xg",
            player_a="AliceReal",
            player_b="BobReal",
            match_length=13,
            raw_metadata_json=json.dumps({"winner": "AliceReal"}),
        )
        db.add(match)
        db.flush()

        board = BoardState.opening()
        pos = Position(
            match_id=match.id,
            game_num=1,
            move_num=1,
            player_name="AliceReal",
            xgid="XGID=-b----E-C---eE---c-e----B-:0:0:1:31:0:0:0:13:10",
            board_json=json.dumps(board.to_dict()),
            dice="3-1",
            match_length=13,
            away_player=13,
            away_opp=13,
            crawford=False,
            cube_value=1,
            cube_owner=0,
            recorded_move="8/5 6/5",
            best_move="8/5 6/5",
            candidates_json=json.dumps([{"move": "8/5 6/5", "equity": 0.21}]),
            analysis_source="xg",
        )
        db.add(pos)
        db.flush()

        bm = Benchmark(name="Test Benchmark", description="From AliceReal")
        db.add(bm)
        db.flush()

        item = BenchmarkItem(
            benchmark_id=bm.id,
            position_id=pos.id,
            framing_mode="contrast",
            dataset_split="train",
            target_move="8/5 6/5",
            contrast_move="24/23 13/10",
            # Quotes a file whose match is no longer in the database.
            expert_reference_note="Blunder from Zoë - CarolReal 13pt Backgammon Studio 2025.xg: on roll",
            gold_checklist_json=json.dumps([{"id": "c1", "text": "Zoë missed the 5-point"}]),
        )
        db.add(item)
        db.flush()

        fm = FailureMode(
            benchmark_id=bm.id,
            code="PIP_RACE_FLIP",
            name="Pip race direction flipped",
            severity="blocker",
        )
        db.add(fm)

        run1 = ExperimentRun(
            benchmark_id=bm.id,
            model_provider="omlx",
            model_id="Qwen4-35B-A3B-4bit",
            prompt_mode="engine_grounded",
            board_rep="structured_xgid",
            params_json=json.dumps(
                {
                    "temperature": 0.2,
                    "max_tokens": 4096,
                    "api_key": "sk-secret-must-strip",
                    "base_url": "http://127.0.0.1:8000/v1",
                    "prompt_label": "v1+facts-v1",
                }
            ),
        )
        run2 = ExperimentRun(
            benchmark_id=bm.id,
            model_provider="openai",
            model_id="gpt-6.2-sol",
            prompt_mode="engine_grounded",
            board_rep="structured_xgid",
            params_json=json.dumps({"effort": "medium", "prompt_label": "v4+facts-v1.2"}),
        )
        db.add_all([run1, run2])
        db.flush()

        resp1 = LLMResponse(
            run_id=run1.id,
            benchmark_item_id=item.id,
            rendered_image_path="/Users/secret/local/render.png",
            response_text="Play 8/5 6/5 to make the 5-point.",
            thinking_trace="Checking 5-point prime.",
            code_eval_passed=True,
            code_eval_json=json.dumps({"passed": True, "failed_count": 0, "checks": []}),
            cost_usd=0.0,
        )
        resp2 = LLMResponse(
            run_id=run2.id,
            benchmark_item_id=item.id,
            response_text="Play 8/5 6/5 immediately to secure the golden 5-point.",
            code_eval_passed=True,
            code_eval_json=json.dumps({"passed": True, "failed_count": 0, "checks": []}),
            cost_usd=0.0086,
        )
        db.add_all([resp1, resp2])
        db.flush()

        sess1 = ReviewSession(benchmark_id=bm.id, name="Session 1", status="finalized")
        sess2 = ReviewSession(benchmark_id=bm.id, name="Session 2", status="in_progress")
        db.add_all([sess1, sess2])
        db.flush()

        rev1 = ResponseReview(
            session_id=sess1.id,
            response_id=resp1.id,
            blind_alias="Model A",
            verdict="pass",
            open_coding_note="Clean note referencing AliceReal.",
        )
        rev2 = ResponseReview(
            session_id=sess2.id,
            response_id=resp2.id,
            blind_alias="Model B",
            verdict=None,
        )
        db.add_all([rev1, rev2])
        db.flush()
        db.add(
            InlineAnnotation(
                review_id=rev1.id, selected_text="BobReal", category="Clear Coaching", comment="alicereal's plan"
            )
        )

        jr1 = LLMJudgeRun(
            session_id=sess1.id,
            benchmark_id=bm.id,
            judge_provider="anthropic",
            judge_model_id="claude-sonnet-5-5",
        )
        jr2 = LLMJudgeRun(
            session_id=sess2.id,
            benchmark_id=bm.id,
            judge_provider="openai",
            judge_model_id="gpt-6.2-sol",
        )
        db.add_all([jr1, jr2])
        db.flush()

        db.add_all(
            [
                LLMJudgeVerdict(
                    judge_run_id=jr1.id,
                    review_id=rev1.id,
                    response_id=resp1.id,
                    verdict="pass",
                    reasoning="Accurate.",
                ),
                LLMJudgeVerdict(
                    judge_run_id=jr2.id,
                    review_id=rev2.id,
                    response_id=resp2.id,
                    verdict="pass",
                    reasoning="Accurate.",
                ),
            ]
        )
        db.commit()


def test_sanitize_json_strips_secrets_and_preserves_tokens():
    cleaned = sanitize_json_obj(
        {
            "max_tokens": 4096,
            "api_key": "sk-123",
            "nested": {"access_token": "tok", "base_url": "http://localhost", "ok": True},
            "local_path": "/Users/hendrik/file.png",
        }
    )
    assert cleaned == {"max_tokens": 4096, "nested": {"ok": True}, "local_path": "file.png"}


def test_export_databricks_capstone_batches_and_anonymization(tmp_path: Path):
    db_path = tmp_path / "test.db"
    out_dir = tmp_path / "export"
    _build_fixture_db(db_path)

    manifest = export_databricks_capstone(
        db_path=db_path,
        out_dir=out_dir,
        catalog="workspace",
        run_cutoff_id=1,
        session_cutoff_id=1,
        judge_run_cutoff_id=1,
        anonymize_players=True,
        render_boards=True,
        copy_sample_xg=False,
    )

    assert manifest["referential_integrity"]["verified"] is True
    assert manifest["batches"]["batch_01"]["table_counts"]["experiment_runs"] == 1
    assert manifest["batches"]["batch_02"]["table_counts"]["experiment_runs"] == 1
    assert manifest["unstructured_assets"]["board_renders_count"] == 1
    assert (out_dir / "README_DATABRICKS.md").exists()

    # Check anonymization & secret scrubbing across exported JSONL
    matches_line = (
        out_dir / "volumes/eval_snapshots/batch_01/matches/matches_batch_01.jsonl"
    ).read_text(encoding="utf-8")
    assert "AliceReal" not in matches_line
    assert "BobReal" not in matches_line
    assert "Player_01" in matches_line

    runs_line = (
        out_dir / "volumes/eval_snapshots/batch_01/experiment_runs/experiment_runs_batch_01.jsonl"
    ).read_text(encoding="utf-8")
    assert "sk-secret-must-strip" not in runs_line
    assert "127.0.0.1" not in runs_line
    assert "4096" in runs_line

    resp_line = (
        out_dir / "volumes/eval_snapshots/batch_01/llm_responses/llm_responses_batch_01.jsonl"
    ).read_text(encoding="utf-8")
    assert "/Users/secret" not in resp_line
    assert "/Volumes/workspace/neonjudge_raw/board_renders/" in resp_line


HANDLES = ("AliceReal", "BobReal", "CarolReal", "Zoë", "DaveReal", "ErinReal")


def _files_naming_a_player(out_dir: Path) -> list[str]:
    hits = []
    for path in out_dir.rglob("*"):
        blob = path.name.lower().encode() + (path.read_bytes().lower() if path.is_file() else b"")
        # Also look for the \\uXXXX form that JSON uses for non-ASCII letters.
        if any(h.lower().encode() in blob or json.dumps(h.lower())[1:-1].encode() in blob for h in HANDLES):
            hits.append(path.name)
    return hits


def _sample_dir(tmp_path: Path) -> Path:
    sample_dir = tmp_path / "samples"
    sample_dir.mkdir()
    (sample_dir / "DaveReal - ErinReal 13pt Backgammon Studio 2025.xg").write_bytes(b"xg DaveReal")
    return sample_dir


def test_anonymized_export_names_no_player_anywhere(tmp_path: Path):
    _build_fixture_db(tmp_path / "test.db")
    out_dir, sample_dir = tmp_path / "export", _sample_dir(tmp_path)

    # An earlier export with names leaves .xg copies behind; the anonymized one must clear them.
    export_databricks_capstone(
        tmp_path / "test.db", out_dir, anonymize_players=False, render_boards=False, sample_dir=sample_dir
    )
    assert _files_naming_a_player(out_dir)
    own_file = out_dir / "volumes/xg_matches/notes.txt"
    own_file.write_text("mine")

    manifest = export_databricks_capstone(tmp_path / "test.db", out_dir, render_boards=False, sample_dir=sample_dir)
    assert _files_naming_a_player(out_dir) == []
    assert manifest["xg_files_with_player_names"] == 0
    assert own_file.exists()


def test_xg_files_in_an_anonymized_export_are_declared(tmp_path: Path):
    _build_fixture_db(tmp_path / "test.db")
    manifest = export_databricks_capstone(
        tmp_path / "test.db",
        tmp_path / "export",
        render_boards=False,
        copy_sample_xg=True,
        sample_dir=_sample_dir(tmp_path),
    )
    assert manifest["xg_files_with_player_names"] == 1


def test_redaction_leaves_ordinary_words_alone():
    names = PlayerAnonymizer()
    names.alias("Al")
    names.alias("On Roll")  # placeholder used by the seeded benchmarks
    assert names.redact_text("Also, Al is on roll.") == "Also, Player_01 is on roll."
    row = {"model_id": "al-7b", "response_text": "al"}
    assert names.redact_row(row) == {"model_id": "al-7b", "response_text": "Player_01"}
