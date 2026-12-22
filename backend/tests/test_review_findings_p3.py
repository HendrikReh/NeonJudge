"""Regression tests for the P3 findings of the 2026-12-21 codebase review (NeonJudge-azw)."""

from __future__ import annotations

import asyncio
import json
import logging
import struct
import tomllib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

from app.config import DefaultsConfig, GnubgConfig, HttpConfig, JudgeConfig, RunnerConfig, Settings, UiConfig, settings
from app.db.database import Base, add_missing_columns, get_db
from app.db.models import ExperimentRun, FailureMode, Position, ResponseReview
from app.db.schemas import ExperimentLaunchRequest, ModelSpec
from app.engine.board import BoardState
from app.engine.render_png import render_board_png
from app.engine.xgid import canonical_xgid, decode_xgid, encode_xgid
from app.evals.failure_modes import STARTER_MODES
from app.main import app
from app.parsers import xg_parser
from app.parsers.bgf_parser import parse_bgf_bytes
from app.parsers.xg_parser import parse_xg_bytes
from app.runners import orchestrator, registry
from app.runners.base import estimate_cost_usd, model_rates

SAMPLE_DATA = Path(__file__).resolve().parents[2] / "sample_data"


@pytest.fixture()
def env(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'p3.db'}", connect_args={"check_same_thread": False})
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


def _session_items(client, session_id):
    return client.get(f"/api/reviews/sessions/{session_id}").json()["items"]


def _count_queries(factory, call):
    queries = []

    def record(_conn, _cursor, statement, *_args):
        queries.append(statement)

    eng = factory.kw["bind"]
    event.listen(eng, "before_cursor_execute", record)
    try:
        call()
    finally:
        event.remove(eng, "before_cursor_execute", record)
    return len(queries)


# --- NeonJudge-azw.6: board PNGs appear complete or not at all ---------------------------------


def test_board_png_is_never_visible_half_written(tmp_path, monkeypatch):
    real_save = Image.Image.save
    seen_during_save = []

    def spy(self, fp, *args, **kwargs):
        real_save(self, fp, *args, **kwargs)
        seen_during_save.extend(tmp_path.glob("board_*.png"))

    monkeypatch.setattr(Image.Image, "save", spy)
    path = render_board_png(BoardState.opening(), tmp_path, cube_label="1", dice=(3, 1))
    assert seen_during_save == []
    assert [p.name for p in tmp_path.iterdir()] == [path.name]
    with Image.open(path) as img:
        img.load()

    def broken(self, fp, *args, **kwargs):
        fp.write(b"\x89PNG half")
        raise OSError("disk full")

    monkeypatch.setattr(Image.Image, "save", broken)
    with pytest.raises(OSError):
        render_board_png(BoardState.opening(), tmp_path, cube_label="1", dice=(6, 5))
    assert [p.name for p in tmp_path.iterdir()] == [path.name]  # no partial image, no leftover temp file


# --- NeonJudge-azw.10: one definition per failure mode -----------------------------------------


def _note(client, session_id, note):
    review = _session_items(client, session_id)[0]["reviews"][0]
    client.patch(f"/api/reviews/{review['review_id']}", json={"verdict": "fail", "open_coding_note": note})


def test_suggestions_reuse_the_seeded_modes(env):
    client, _factory, bm_id, sess_id = env
    _note(client, sess_id, "claims zero blots, wrong pip total and ignores the match score")
    suggestions = client.post(f"/api/taxonomy/{bm_id}/suggest-clusters").json()["suggestions"]
    assert {s["code"] for s in suggestions} == {"BOARD_HALLUC", "PIP_RACE_FLIP", "SCORE_BLIND"}
    assert all(s["already_exists"] for s in suggestions)


@pytest.mark.parametrize("old_code", ["BLOT_HALLUC", "BLOT_HALLUCINATION"])
def test_suggestions_use_the_stored_code_of_older_benchmarks(env, old_code):
    client, factory, bm_id, sess_id = env
    with factory() as db:
        mode = db.query(FailureMode).filter_by(benchmark_id=bm_id, code="BOARD_HALLUC").one()
        mode.code, mode.name = old_code, "My wording"
        db.commit()
    _note(client, sess_id, "claims zero blots")
    (suggestion,) = client.post(f"/api/taxonomy/{bm_id}/suggest-clusters").json()["suggestions"]
    assert (suggestion["code"], suggestion["name"], suggestion["already_exists"]) == (old_code, "My wording", True)


def test_every_failure_mode_code_names_one_concept():
    codes = [c for m in STARTER_MODES for c in (m.code, *m.aliases)]
    assert len(codes) == len(set(codes))


# --- NeonJudge-azw.11: a .bgf position agrees with its XGID ------------------------------------


def test_bgf_position_metadata_comes_from_the_move_xgid():
    xgid = encode_xgid(
        BoardState.opening(), dice=(3, 1), score_player=12, score_opp=4, crawford=True, match_length=13
    )
    xml = (
        '<match player1="A" player2="B" matchLength="7"><game score1="0" score2="0" crawford="false">'
        f'<move player="1" xgid="{xgid}" played="8/5 6/5"/>'
        '<move player="2" dice="42" played="8/4 6/4"/></game></match>'
    )
    with_xgid, without = parse_bgf_bytes(xml.encode()).positions
    decoded = decode_xgid(with_xgid.xgid)
    assert (with_xgid.crawford, with_xgid.match_length) == (True, 13) == (decoded.crawford, decoded.match_length)
    assert (with_xgid.away_player, with_xgid.away_opp) == (1, 9)
    assert (without.crawford, without.match_length) == (False, 7)  # no XGID: the game's own values


# --- NeonJudge-azw.12: a failed run says why ---------------------------------------------------

SECRET = "sk-test-secret-1234567890"


def _failed_run(factory, bm_id, monkeypatch):
    def boom(*_args, **_kwargs):
        raise RuntimeError(f"template broke near {SECRET}")

    monkeypatch.setattr(settings, "openai_api_key", SECRET)
    monkeypatch.setattr(orchestrator, "build_checkerplay_prompt", boom)
    with factory() as db:
        req = ExperimentLaunchRequest(benchmark_id=bm_id, models=[ModelSpec(provider="mock", model_id="m")])
        run_id = orchestrator.create_runs(db, req)[0].id
    asyncio.run(orchestrator.process_runs(factory, [run_id]))
    return run_id


def _run(client, run_id):
    return next(r for r in client.get("/api/experiments/runs").json() if r["id"] == run_id)


def test_failed_run_stores_and_logs_a_redacted_error(env, monkeypatch, caplog):
    client, factory, bm_id, _sess_id = env
    with caplog.at_level(logging.ERROR, logger="app.runners.orchestrator"):
        run_id = _failed_run(factory, bm_id, monkeypatch)
    run = _run(client, run_id)
    assert run["status"] == "failed"
    assert run["run_error"] == "RuntimeError: template broke near ***"
    assert f"Experiment run {run_id} failed" in caplog.text and "build_checkerplay_prompt" in caplog.text
    assert SECRET not in caplog.text

    with factory() as db:  # resuming starts with a clean slate
        assert orchestrator.requeue_run(db, db.get(ExperimentRun, run_id))
    assert _run(client, run_id)["run_error"] is None


def test_run_error_is_hidden_while_a_blind_session_covers_the_run(env):
    client, factory, bm_id, sess_id = env
    with factory() as db:
        for run in db.query(ExperimentRun).filter_by(benchmark_id=bm_id):
            run.run_error = "RuntimeError: names the model"
        db.commit()
    assert {r["run_error"] for r in client.get("/api/experiments/runs").json()} == {None}
    client.post(f"/api/reviews/sessions/{sess_id}/finalize")
    assert {r["run_error"] for r in client.get("/api/experiments/runs").json()} == {"RuntimeError: names the model"}


def test_run_error_column_is_added_to_an_older_database(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    Base.metadata.create_all(bind=eng)
    with eng.begin() as conn:
        conn.execute(text("ALTER TABLE experiment_runs DROP COLUMN run_error"))
    assert add_missing_columns(eng) == ["experiment_runs.run_error"]
    assert add_missing_columns(eng) == []


# --- NeonJudge-azw.13: unreadable .xg records are counted --------------------------------------


def test_unreadable_xg_records_are_reported(env, monkeypatch):
    client, *_ = env
    sample = sorted(SAMPLE_DATA.glob("*.xg"))[0]
    clean = parse_xg_bytes(sample.read_bytes(), sample.name)
    assert clean.raw_metadata["skipped_records"] == {}

    calls = iter(range(10**6))
    real = xg_parser.generate_legal_moves

    def flaky(board, dice):
        if next(calls) % 10 == 0:
            raise struct.error("short record")
        return real(board, dice)

    monkeypatch.setattr(xg_parser, "generate_legal_moves", flaky)
    body = client.post("/api/matches/import", files={"file": (sample.name, sample.read_bytes())}).json()
    assert body["skipped_records"] == {"move": len(clean.positions) - body["position_count"]}
    assert body["skipped_records"]["move"] > 0


def test_xg_parser_does_not_hide_programming_errors(monkeypatch):
    def bug(*_args):
        raise TypeError("a bug, not a bad record")

    sample = sorted(SAMPLE_DATA.glob("*.xg"))[0]
    monkeypatch.setattr(xg_parser, "generate_legal_moves", bug)
    with pytest.raises(TypeError):
        parse_xg_bytes(sample.read_bytes(), sample.name)


# --- NeonJudge-azw.15: annotation and rank endpoints return the review --------------------------


def test_annotation_and_rank_return_the_review_as_the_session_shows_it(env):
    client, _factory, _bm_id, sess_id = env
    item = _session_items(client, sess_id)[0]
    first, second = (r["review_id"] for r in item["reviews"][:2])

    def shown(review_id):
        return next(r for r in _session_items(client, sess_id)[0]["reviews"] if r["review_id"] == review_id)

    added = client.post(
        f"/api/reviews/{first}/annotations", json={"selected_text": "8/5*", "category": "Good", "comment": "x"}
    ).json()
    assert [a["selected_text"] for a in added["annotations"]] == ["8/5*"]
    assert added == shown(first)
    assert added["revealed"] is False and added["model_id"] is None  # still blinded

    deleted = client.delete(f"/api/reviews/annotations/{added['annotations'][0]['id']}").json()
    assert deleted["annotations"] == [] and deleted == shown(first)

    other_item = _session_items(client, sess_id)[1]["reviews"][0]["review_id"]
    ranked = client.post(
        f"/api/reviews/sessions/{sess_id}/items/{item['item']['id']}/rank",
        json={"rankings": [{"review_id": i, "rank_order": n} for n, i in enumerate((first, second, other_item), 1)]},
    ).json()["reviews"]
    assert {r["review_id"]: r["rank_order"] for r in ranked} == {first: 1, second: 2}
    assert ranked[0] == shown(ranked[0]["review_id"])


# --- NeonJudge-azw.16: taxonomy queries do not grow with the number of reviews ------------------


def test_taxonomy_endpoints_use_a_fixed_number_of_queries(env):
    client, factory, bm_id, sess_id = env

    def queries():
        return (
            _count_queries(factory, lambda: client.get(f"/api/taxonomy/{bm_id}")),
            _count_queries(factory, lambda: client.post(f"/api/taxonomy/{bm_id}/suggest-clusters")),
        )

    before = queries()
    with factory() as db:
        for rev in db.query(ResponseReview).filter_by(session_id=sess_id).all():
            db.add_all(
                ResponseReview(session_id=sess_id, response_id=rev.response_id, blind_alias=f"copy {n}", verdict="fail")
                for n in range(5)
            )
        db.commit()
    assert queries() == before
    assert max(before) < 10


# --- NeonJudge-azw.17: the match list filters before it serializes ------------------------------


def test_match_positions_filters_and_light_payload(env):
    client, factory, *_ = env
    sample = sorted(SAMPLE_DATA.glob("*.xg"))[0]
    match_id = client.post("/api/matches/import", files={"file": (sample.name, sample.read_bytes())}).json()["id"]
    url = f"/api/matches/{match_id}/positions"
    with factory() as db:
        stored = [
            (p.id, p.legal_move_count, p.equity_loss, json.loads(p.board_json)["is_contact"])
            for p in db.query(Position).filter_by(match_id=match_id).order_by(Position.game_num, Position.move_num)
        ]

    def ids(**params):
        return [p["id"] for p in client.get(url, params=params).json()]

    assert ids(hide_forced=False) == [i for i, *_ in stored]
    assert ids() == [i for i, n, *_ in stored if n > 1]
    assert ids(hide_forced=False, min_equity_loss=0) == [i for i, _, loss, _ in stored if loss is not None]
    blunders = ids(min_equity_loss=0.05)
    assert blunders == [i for i, n, loss, _ in stored if n > 1 and loss is not None and loss >= 0.05] != []
    assert ids(contact_only=True) == [i for i, n, _, contact in stored if n > 1 and contact]
    close = client.get(url, params={"max_equity_gap": 0.01}).json()
    assert close and all(p["top_equity_gap"] <= 0.01 for p in close)

    candidate = client.get(url).json()[0]["candidates"][0]
    assert "resulting_board" not in candidate and candidate["steps"]


# --- NeonJudge-azw.19: every provider key is redacted -------------------------------------------


def test_api_keys_covers_every_key_a_provider_sends(monkeypatch):
    names = [n for n in Settings.model_fields if n.endswith("_api_key")]
    for name in names:
        monkeypatch.setattr(settings, name, f"secret-of-{name}")
    used = {key for _, key in (f() for f in registry._OPENAI_COMPATIBLE.values())}
    used |= {key() for _, key in registry._NATIVE.values()}
    assert used == set(settings.api_keys()) == {f"secret-of-{n}" for n in names}


# --- NeonJudge-azw.21: one canonical XGID --------------------------------------------------------


def test_canonical_xgid_is_the_same_for_both_encodings_of_a_position():
    board = BoardState.from_point_maps(you={24: 2, 13: 4, 6: 5}, opp={1: 1, 12: 4, 19: 5})
    mine = encode_xgid(board, cube_value=2, cube_owner=1, dice=(6, 1), score_player=3, score_opp=5, match_length=7)
    theirs = encode_xgid(
        board.swap_sides(), cube_value=2, cube_owner=-1, turn=-1, dice=(6, 1),
        score_player=5, score_opp=3, match_length=7,
    )
    assert mine != theirs
    assert canonical_xgid(theirs) == canonical_xgid(mine) == mine


# --- NeonJudge-azw.23: configuration has one source ----------------------------------------------


def test_code_defaults_match_neonjudge_toml():
    shipped = tomllib.loads((Path(__file__).resolve().parents[1] / "neonjudge.toml").read_text(encoding="utf-8"))
    sections = {
        "http": HttpConfig, "runner": RunnerConfig, "defaults": DefaultsConfig,
        "judge": JudgeConfig, "gnubg": GnubgConfig, "ui": UiConfig,
    }
    for name, model in sections.items():
        assert model().model_dump() == model.model_validate(shipped[name]).model_dump(), name
    for key, value in shipped.items():
        if not isinstance(value, dict):
            assert Settings.model_fields[key].default == value, key


def test_meta_serves_judge_defaults_and_providers(monkeypatch):
    monkeypatch.setattr(settings.judge, "default_model_id", "my-judge")
    meta = TestClient(app).get("/api/meta").json()
    assert meta["defaults"]["judge_run"]["model_id"] == "my-judge"
    assert set(meta["providers"]) == {*registry.SUPPORTED_PROVIDERS, "mock"}


# --- NeonJudge-azw.28: price lookup ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("model_id", "priced_as"),
    [
        ("openai/gpt-4o-mini", "gpt-4o-mini"),
        ("openai/gpt-4.1", "gpt-4.1"),
        ("anthropic/claude-opus-4.8", "claude-opus-4-8"),  # OpenRouter writes versions with a dot
        ("anthropic/claude-3.7-sonnet:thinking", "claude-3-7-sonnet"),
        ("google/gemini-2.5-flash", "gemini-2.5-flash"),
        ("claude-opus-4-20250514", "claude-opus-4"),
        ("o3-2025-04-16", "o3"),
    ],
)
def test_prices_match_by_model_id_prefix(model_id, priced_as):
    assert model_rates(model_id) == settings.pricing.models[priced_as]


@pytest.mark.parametrize("model_id", ["vendor/turbo3", "qwen/solo3-mini", "o30", "gpt-4-1106-preview", "o3/other"])
def test_prices_do_not_match_inside_other_names(model_id, monkeypatch):
    monkeypatch.setattr(settings.pricing, "fallback", (99.0, 199.0))  # no listed model costs this
    assert model_rates(model_id) == (99.0, 199.0)
    assert estimate_cost_usd("openrouter", model_id, 10**6, 0) == 99.0
