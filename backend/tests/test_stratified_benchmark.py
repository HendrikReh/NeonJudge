"""CI-independent tests for the 18-position stratified GNU Backgammon 2-ply benchmark."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.database import Base, get_db
from app.engine.moves import apply_move_notation, generate_legal_moves
from app.engine.xgid import decode_xgid
from app.main import app
from app.seed_stratified import XG_V2_STRATIFIED_FIXTURE, load_stratified_benchmark_fixture


def test_stratified_benchmark_fixture_integrity_and_legality():
    payload = load_stratified_benchmark_fixture()
    items = payload["items"]
    assert len(items) == 18

    split_counts = {"train": 0, "dev": 0, "test": 0}
    all_tags: set[str] = set()
    for it in items:
        assert it["split"] in split_counts
        split_counts[it["split"]] += 1
        all_tags.update(it["tags"])
        assert it["analysis_source"] == "gnubg_2ply"
        assert len(it["candidates"]) >= 2
        assert len(it["gold_checklist"]) >= 2

        xp = decode_xgid(it["xgid"])
        dice = (int(it["dice"][0]), int(it["dice"][1]))
        assert xp.turn == 1
        assert xp.dice == dice
        legal_boards = {tuple(b.points) for _, b in generate_legal_moves(xp.board, dice)}
        assert len(legal_boards) >= 2
        for cand in it["candidates"]:
            after_b, _ = apply_move_notation(xp.board, cand["move"])
            assert tuple(after_b.points) in legal_boards

    assert split_counts == {"train": 6, "dev": 6, "test": 6}
    for required_tag in ("Opening", "Blitz", "Prime", "Holding", "Bear-off", "Gammon-Go", "Gammon-Save", "Crawford", "DMP"):
        assert required_tag in all_tags


def test_seed_stratified_benchmark_endpoint(tmp_path):
    db_file = tmp_path / "test_stratified.db"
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
    try:
        with TestClient(app) as client:
            res = client.post("/api/benchmarks/seed-stratified")
            assert res.status_code == 200
            body = res.json()
            assert body["item_count"] == 18
            assert body["splits"] == {"train": 6, "dev": 6, "test": 6}

            bm = client.get(f"/api/benchmarks/{body['benchmark_id']}").json()
            assert len(bm["items"]) == 18
            assert {it["dataset_split"] for it in bm["items"]} == {"train", "dev", "test"}

            tax = client.get(f"/api/taxonomy/{body['benchmark_id']}").json()
            assert len(tax["failure_modes"]) >= 4
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_real_xg_blunders_v2_fixture_and_seed_endpoint(tmp_path):
    payload = load_stratified_benchmark_fixture(XG_V2_STRATIFIED_FIXTURE)
    items = payload["items"]
    assert len(items) == 18

    split_counts = {"train": 0, "dev": 0, "test": 0}
    all_tags: set[str] = set()
    for it in items:
        assert it["split"] in split_counts
        split_counts[it["split"]] += 1
        all_tags.update(it["tags"])
        assert it["analysis_source"] == "xg"
        assert it["match_length"] == 13
        assert it["equity_loss"] >= 0.05
        assert it["best_move"] != it["contrast_move"]
        assert len(it["candidates"]) >= 2

        xp = decode_xgid(it["xgid"])
        dice = (int(it["dice"][0]), int(it["dice"][1]))
        assert xp.turn == 1
        assert xp.dice == dice
        legal_boards = {tuple(b.points) for _, b in generate_legal_moves(xp.board, dice)}
        for cand in it["candidates"]:
            after_b, _ = apply_move_notation(xp.board, cand["move"])
            assert tuple(after_b.points) in legal_boards

    assert split_counts == {"train": 6, "dev": 6, "test": 6}
    for required_tag in ("Crawford", "Bar Entry", "Bear-off", "Cubed", "Doubles", "Midgame Contact"):
        assert required_tag in all_tags

    db_file = tmp_path / "test_xg_v2.db"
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
    try:
        with TestClient(app) as client:
            res = client.post("/api/benchmarks/seed-xg-v2")
            assert res.status_code == 200
            body = res.json()
            assert body["item_count"] == 18
            assert body["splits"] == {"train": 6, "dev": 6, "test": 6}
            bm = client.get(f"/api/benchmarks/{body['benchmark_id']}").json()
            assert len(bm["items"]) == 18
            assert all(it["position"]["analysis_source"] == "xg" for it in bm["items"])
    finally:
        app.dependency_overrides.pop(get_db, None)
