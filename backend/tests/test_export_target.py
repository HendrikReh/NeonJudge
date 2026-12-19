"""Exports must report the same target move the experiment prompted and scored (NeonJudge-xn1.4)."""

import csv
import io

from app.db.models import BenchmarkItem
from tests.test_blinding import _client_and_db


def test_csv_target_move_falls_back_to_best_move_like_the_orchestrator(tmp_path):
    client, TestSession = _client_and_db(tmp_path)
    bm_id = client.post("/api/seed-demo").json()["benchmark_id"]

    with TestSession() as db:
        item = db.query(BenchmarkItem).filter(BenchmarkItem.benchmark_id == bm_id).order_by(BenchmarkItem.id).first()
        item_id = item.id
        item.target_move = None
        item.position.best_move = "8/5* 6/5"
        item.position.recorded_move = "13/10 13/11"
        db.commit()
        assert item.resolved_target == "8/5* 6/5"

    sess_id = client.post(
        "/api/reviews/sessions",
        json={"benchmark_id": bm_id, "name": "S", "blind_mode": False, "reveal_policy": "per_position"},
    ).json()["id"]
    review_ids = {
        rev["review_id"]
        for block in client.get(f"/api/reviews/sessions/{sess_id}").json()["items"]
        if block["item"]["id"] == item_id
        for rev in block["reviews"]
    }
    assert review_ids

    rows = list(csv.DictReader(io.StringIO(client.get(f"/api/export/session/{sess_id}/csv").text)))
    targets = {row["target_move"] for row in rows if int(row["review_id"]) in review_ids}
    assert targets == {"8/5* 6/5"}


def test_resolved_target_precedence():
    from app.db.models import Position

    pos = Position(best_move="b", recorded_move="r")
    assert BenchmarkItem(target_move="t", position=pos).resolved_target == "t"
    assert BenchmarkItem(target_move=None, position=pos).resolved_target == "b"
    assert BenchmarkItem(target_move="", position=Position(best_move=None, recorded_move="r")).resolved_target == "r"
