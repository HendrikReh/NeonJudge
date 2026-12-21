"""Benchmarks, curated eval items, Gold Key Concepts, Train/Dev/Test splits, and demo seeder."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db.database import get_db
from ..db.models import Benchmark, BenchmarkItem, ExperimentRun, FailureMode, Position, ReviewSession
from ..db.queries import count_by, get_or_404
from ..db.rows import benchmark_item_row
from ..db.schemas import BenchmarkCreate, BenchmarkItemCreate, BenchmarkItemUpdate
from ..db.serializers import serialize_position, utc_iso
from ..seed_stratified import seed_stratified_benchmark, seed_xg_v2_benchmark

router = APIRouter(prefix="/api/benchmarks", tags=["benchmarks"])


def item_labels(item: BenchmarkItem) -> dict:
    """The expert labels on an item, shared by the API payload and the portable export."""
    return {
        "framing_mode": item.framing_mode,
        "dataset_split": item.dataset_split,
        "contrast_move": item.contrast_move,
        "archetype_tags": json.loads(item.archetype_tags_json or "[]"),
        "gold_checklist": json.loads(item.gold_checklist_json or "[]"),
        "expert_reference_note": item.expert_reference_note,
    }


def serialize_item(item: BenchmarkItem) -> dict:
    return {
        "id": item.id,
        "benchmark_id": item.benchmark_id,
        "position_id": item.position_id,
        **item_labels(item),
        "target_move": item.resolved_target,
        "position": serialize_position(item.position),
    }


def _serialize_export_input(item: BenchmarkItem) -> dict:
    pos_data = serialize_position(item.position)
    dice_pair = item.position.dice_pair or (0, 0)
    return {
        "benchmark_item_id": item.id,
        "dataset_split": item.dataset_split,
        "framing_mode": item.framing_mode,
        "xgid": pos_data["xgid"],
        "dice": [dice_pair[0], dice_pair[1]],
        "match_length": pos_data["match_length"],
        "away_player": pos_data["away_player"],
        "away_opp": pos_data["away_opp"],
        "crawford": pos_data["crawford"],
        "cube_value": pos_data["cube_value"],
        "cube_owner": pos_data["cube_owner"],
        "target_move": item.resolved_target,
        "contrast_move": item.resolved_contrast,
        "recorded_move": pos_data["recorded_move"],
        "best_move": pos_data["best_move"],
        "equity_loss": pos_data["equity_loss"],
        "archetype_tags": json.loads(item.archetype_tags_json or "[]"),
        "gold_checklist": json.loads(item.gold_checklist_json or "[]"),
        "board": pos_data["board"],
        "candidates": pos_data["candidates"],
    }


@router.get("")
def list_benchmarks(db: Session = Depends(get_db)):
    rows = db.query(Benchmark).order_by(Benchmark.created_at.desc()).all()
    items, runs, sessions, modes = (
        count_by(db, model.benchmark_id) for model in (BenchmarkItem, ExperimentRun, ReviewSession, FailureMode)
    )
    return [
        {
            "id": b.id,
            "name": b.name,
            "description": b.description,
            "created_at": utc_iso(b.created_at),
            "item_count": items.get(b.id, 0),
            "run_count": runs.get(b.id, 0),
            "session_count": sessions.get(b.id, 0),
            "failure_mode_count": modes.get(b.id, 0),
        }
        for b in rows
    ]


@router.post("")
def create_benchmark(req: BenchmarkCreate, db: Session = Depends(get_db)):
    bm = Benchmark(name=req.name, description=req.description)
    db.add(bm)
    db.commit()
    db.refresh(bm)
    return {"id": bm.id, "name": bm.name, "description": bm.description}


@router.post("/seed-stratified")
def seed_stratified_route(db: Session = Depends(get_db)):
    return seed_stratified_benchmark(db)


@router.post("/seed-xg-v2")
def seed_xg_v2_route(db: Session = Depends(get_db)):
    return seed_xg_v2_benchmark(db)


@router.get("/{benchmark_id}")
def get_benchmark(benchmark_id: int, db: Session = Depends(get_db)):
    bm = get_or_404(db, Benchmark, benchmark_id, "Benchmark")
    return {
        "id": bm.id,
        "name": bm.name,
        "description": bm.description,
        "created_at": utc_iso(bm.created_at),
        "items": [serialize_item(it) for it in bm.items],
    }


@router.get("/{benchmark_id}/export-inputs")
def export_benchmark_inputs(benchmark_id: int, db: Session = Depends(get_db)):
    """Export canonical benchmark position inputs for external systems (e.g. NeonDojo)."""
    bm = get_or_404(db, Benchmark, benchmark_id, "Benchmark")
    items = (
        db.query(BenchmarkItem)
        .filter(BenchmarkItem.benchmark_id == benchmark_id)
        .order_by(BenchmarkItem.id.asc())
        .all()
    )
    return {
        "schema_version": "1.0",
        "benchmark_id": bm.id,
        "benchmark_name": bm.name,
        "description": bm.description,
        "item_count": len(items),
        "items": [_serialize_export_input(it) for it in items],
    }


@router.delete("/{benchmark_id}")
def delete_benchmark(benchmark_id: int, db: Session = Depends(get_db)):
    bm = get_or_404(db, Benchmark, benchmark_id, "Benchmark")
    db.delete(bm)
    db.commit()
    return {"deleted": benchmark_id}


@router.post("/{benchmark_id}/items")
def add_benchmark_item(benchmark_id: int, req: BenchmarkItemCreate, db: Session = Depends(get_db)):
    get_or_404(db, Benchmark, benchmark_id, "Benchmark")
    pos = get_or_404(db, Position, req.position_id, "Position")

    item = benchmark_item_row(
        benchmark_id,
        pos,
        framing_mode=req.framing_mode,
        dataset_split=req.dataset_split,
        target_move=req.target_move,
        contrast_move=req.contrast_move,
        archetype_tags=req.archetype_tags,
        gold_checklist=[g.model_dump() for g in req.gold_checklist],
        expert_reference_note=req.expert_reference_note,
    )
    item.target_move = item.resolved_target
    item.contrast_move = item.resolved_contrast
    db.add(item)
    db.commit()
    db.refresh(item)
    return serialize_item(item)


@router.patch("/items/{item_id}")
def update_benchmark_item(item_id: int, req: BenchmarkItemUpdate, db: Session = Depends(get_db)):
    item = get_or_404(db, BenchmarkItem, item_id, "Benchmark item")
    if req.framing_mode is not None:
        item.framing_mode = req.framing_mode
    if req.dataset_split is not None:
        item.dataset_split = req.dataset_split
    if req.target_move is not None:
        item.target_move = req.target_move
    if req.contrast_move is not None:
        item.contrast_move = req.contrast_move
    if req.archetype_tags is not None:
        item.archetype_tags_json = json.dumps(req.archetype_tags)
    if req.gold_checklist is not None:
        item.gold_checklist_json = json.dumps([g.model_dump() for g in req.gold_checklist])
    if req.expert_reference_note is not None:
        item.expert_reference_note = req.expert_reference_note
    db.commit()
    db.refresh(item)
    return serialize_item(item)


@router.delete("/items/{item_id}")
def delete_benchmark_item(item_id: int, db: Session = Depends(get_db)):
    item = get_or_404(db, BenchmarkItem, item_id, "Benchmark item")
    db.delete(item)
    db.commit()
    return {"deleted": item_id}
