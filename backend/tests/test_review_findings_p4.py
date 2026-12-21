"""Regression tests for the P4 findings of the 2026-12-21 codebase review (NeonJudge-azw)."""

from __future__ import annotations

import importlib
import pkgutil
import random
import subprocess
import sys
from datetime import UTC, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

import app as app_package
from app.db.database import Base, get_db
from app.db.models import BenchmarkItem, LLMResponse, Match, Position, ResponseReview, ReviewSession
from app.db.serializers import utc_iso
from app.engine.analysis import candidate_from_notation
from app.main import app
from app.routers import matches
from app.routers.reviews import _alias_label


@pytest.fixture()
def env(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'p4.db'}", connect_args={"check_same_thread": False})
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


def _statements(factory, call):
    seen = []

    def record(_conn, _cursor, statement, *_args):
        seen.append(statement)

    eng = factory.kw["bind"]
    event.listen(eng, "before_cursor_execute", record)
    try:
        call()
    finally:
        event.remove(eng, "before_cursor_execute", record)
    return seen


# --- NeonJudge-azw.22: gnubg analysis replaces the previous engine's equity loss -----------------


@pytest.mark.parametrize(
    ("recorded", "expected"),
    [
        ("13/7 8/7", 0.12),  # listed under the same notation
        ("8/7 13/7", 0.12),  # listed under another notation: matched by the resulting board
        ("24/18 13/12", None),  # not listed: the old loss must not stay beside the new analysis source
    ],
)
def test_gnubg_analysis_updates_the_equity_loss(env, monkeypatch, recorded, expected):
    client, factory, *_ = env
    with factory() as db:
        pos = db.query(Position).filter(Position.dice == "6-1").first() or db.query(Position).first()
        pos.recorded_move, pos.equity_loss, pos.analysis_source = recorded, 0.777, "xg"
        board, pos_id = pos.board_state, pos.id
        db.commit()
    candidates = [
        candidate_from_notation(board, 1, "24/18", equity=0.3, diff=0.0).to_dict(),
        candidate_from_notation(board, 2, "13/7 8/7", equity=0.18, diff=-0.12).to_dict(),
    ]
    monkeypatch.setattr(matches, "analyze_position_with_gnubg", lambda *_a, **_k: candidates)
    body = client.post(f"/api/matches/positions/{pos_id}/analyze-gnubg").json()
    assert body["equity_loss"] == expected
    assert (body["best_move"], body["analysis_source"][:5]) == ("24/18", "gnubg")


# --- NeonJudge-azw.29: list endpoints count in SQL -----------------------------------------------


def test_list_endpoints_count_in_sql(env):
    client, factory, bm_id, sess_id = env
    urls = ("/api/matches", "/api/benchmarks", "/api/reviews/sessions")

    def queries():
        return [len(_statements(factory, lambda url=url: client.get(url))) for url in urls]

    with factory() as db:
        reviews = db.query(ResponseReview).filter_by(session_id=sess_id).all()
        reviews[0].verdict, reviews[1].verdict, total = "pass", "fail", len(reviews)
        db.commit()
    before = queries()
    with factory() as db:  # empty ones: they have no row in the grouped counts
        db.add(Match(filename="empty.mat", format="mat", player_a="A", player_b="B", match_length=7))
        db.add(ReviewSession(benchmark_id=bm_id, name="Empty", seed=1))
        db.commit()
    empty_bm = client.post("/api/benchmarks", json={"name": "Empty", "description": ""}).json()["id"]
    assert queries() == before == [2, 5, 2]

    with factory() as db:
        stored = {m.id: len(m.positions) for m in db.query(Match)}
        items = db.query(BenchmarkItem).filter_by(benchmark_id=bm_id).count()
    assert {m["id"]: m["position_count"] for m in client.get(urls[0]).json()} == stored
    benchmarks = {b["id"]: b for b in client.get(urls[1]).json()}
    counts = ("item_count", "run_count", "session_count", "failure_mode_count")
    assert [benchmarks[empty_bm][k] for k in counts] == [0, 0, 0, 0]
    assert benchmarks[bm_id]["item_count"] == items and benchmarks[bm_id]["session_count"] == 2
    sessions = {s["name"]: s for s in client.get(urls[2]).json()}
    tallies = ("total_traces", "labeled_traces", "human_pass_count")
    assert [sessions["Empty"][k] for k in tallies] == [0, 0, 0]
    assert [s for s in sessions.values() if s["id"] == sess_id][0]["total_traces"] == total
    assert [[s[k] for k in tallies] for s in sessions.values() if s["id"] == sess_id] == [[total, 2, 1]]


def test_creating_a_session_keeps_the_seeded_order_and_loads_no_texts(env):
    client, factory, bm_id, _sess_id = env
    seed, created = 4711, {}

    def create():
        payload = {"benchmark_id": bm_id, "name": "Order", "blind_mode": True, "seed": seed}
        created.update(client.post("/api/reviews/sessions", json=payload).json())

    statements = _statements(factory, create)
    assert not any("response_text" in s for s in statements)

    # The aliases of a seed are part of its contract: a session can be recreated from it.
    expected = []
    with factory() as db:
        for item in db.query(BenchmarkItem).filter_by(benchmark_id=bm_id).order_by(BenchmarkItem.id):
            ids = [r for (r,) in db.query(LLMResponse.id).filter_by(benchmark_item_id=item.id).order_by(LLMResponse.id)]
            random.Random(seed * 10007 + item.id * 97).shuffle(ids)
            expected += [(rid, _alias_label(i)) for i, rid in enumerate(ids)]
        rows = db.query(ResponseReview).filter_by(session_id=created["id"]).order_by(ResponseReview.id)
        assert [(r.response_id, r.blind_alias) for r in rows] == expected != []
    assert created["total_traces"] == len(expected)


# --- NeonJudge-azw.30: timestamps say that they are UTC ------------------------------------------


def test_utc_iso_adds_the_offset_sqlite_drops():
    assert utc_iso(datetime(2026, 12, 21, 21, 32, 12)) == "2026-12-21T21:32:12+00:00"
    cet = datetime(2026, 12, 21, 22, 32, 12, tzinfo=timezone(timedelta(hours=1)))
    assert utc_iso(cet) == "2026-12-21T21:32:12+00:00"
    assert utc_iso(None) is None


def test_every_api_timestamp_has_a_utc_offset(env):
    client, _factory, bm_id, sess_id = env
    first = client.get(f"/api/reviews/sessions/{sess_id}").json()["items"][0]["reviews"][0]["review_id"]
    client.patch(f"/api/reviews/{first}", json={"verdict": "fail"})
    fields = {"name": "Dated", "notes": ""} | client.get("/api/prompts/built-in").json()
    client.post("/api/prompts", json=fields)
    judge = {"session_id": sess_id, "judge_provider": "mock", "judge_model_id": "mock-binary-judge"}
    client.post("/api/judges/run", json=judge)

    found = {}

    def walk(node, url):
        if isinstance(node, dict):
            for key, value in node.items():
                if key.endswith("_at") and value is not None:
                    found.setdefault(url, []).append(value)
                walk(value, url)
        elif isinstance(node, list):
            for value in node:
                walk(value, url)

    urls = (
        "/api/matches", "/api/benchmarks", f"/api/benchmarks/{bm_id}", "/api/experiments/runs", "/api/prompts",
        "/api/reviews/sessions", f"/api/reviews/sessions/{sess_id}", f"/api/judges/session/{sess_id}",
    )
    for url in urls:
        walk(client.get(url).json(), url)
    assert set(found) == set(urls)
    now = datetime.now(UTC)
    for value in (v for values in found.values() for v in values):
        assert abs(now - datetime.fromisoformat(value)) < timedelta(minutes=5), value


# --- NeonJudge-azw.32: packages import nothing on their own --------------------------------------


def test_importing_the_runners_package_does_not_load_the_orchestrator():
    code = "import sys, app.runners.base; print('app.runners.orchestrator' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"


def test_every_module_imports():
    for module in pkgutil.walk_packages(app_package.__path__, "app."):
        importlib.import_module(module.name)
