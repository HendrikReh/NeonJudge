"""Benchmarks, curated eval items, Gold Key Concepts, Train/Dev/Test splits, and demo seeder."""

from __future__ import annotations

import json
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db.database import get_db
from ..db.models import Benchmark, BenchmarkItem, Position
from ..db.schemas import BenchmarkCreate, BenchmarkItemCreate, BenchmarkItemUpdate
from ..seed_stratified import seed_stratified_benchmark, seed_xg_v2_benchmark
from .matches import _serialize_position

router = APIRouter(prefix="/api/benchmarks", tags=["benchmarks"])


def _serialize_item(item: BenchmarkItem) -> dict:
    return {
        "id": item.id,
        "benchmark_id": item.benchmark_id,
        "position_id": item.position_id,
        "framing_mode": item.framing_mode,
        "dataset_split": item.dataset_split,
        "target_move": item.target_move or item.position.best_move or item.position.recorded_move,
        "contrast_move": item.contrast_move,
        "archetype_tags": json.loads(item.archetype_tags_json or "[]"),
        "gold_checklist": json.loads(item.gold_checklist_json or "[]"),
        "expert_reference_note": item.expert_reference_note,
        "position": _serialize_position(item.position),
    }


@router.get("")
def list_benchmarks(db: Session = Depends(get_db)):
    rows = db.query(Benchmark).order_by(Benchmark.created_at.desc()).all()
    return [
        {
            "id": b.id,
            "name": b.name,
            "description": b.description,
            "created_at": b.created_at.isoformat(),
            "item_count": len(b.items),
            "run_count": len(b.runs),
            "session_count": len(b.sessions),
            "failure_mode_count": len(b.failure_modes),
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
    bm = db.query(Benchmark).filter(Benchmark.id == benchmark_id).first()
    if not bm:
        raise HTTPException(status_code=404, detail="Benchmark not found")
    return {
        "id": bm.id,
        "name": bm.name,
        "description": bm.description,
        "created_at": bm.created_at.isoformat(),
        "items": [_serialize_item(it) for it in bm.items],
    }


@router.delete("/{benchmark_id}")
def delete_benchmark(benchmark_id: int, db: Session = Depends(get_db)):
    bm = db.query(Benchmark).filter(Benchmark.id == benchmark_id).first()
    if not bm:
        raise HTTPException(status_code=404, detail="Benchmark not found")
    db.delete(bm)
    db.commit()
    return {"deleted": benchmark_id}


@router.post("/{benchmark_id}/items")
def add_benchmark_item(benchmark_id: int, req: BenchmarkItemCreate, db: Session = Depends(get_db)):
    bm = db.query(Benchmark).filter(Benchmark.id == benchmark_id).first()
    if not bm:
        raise HTTPException(status_code=404, detail="Benchmark not found")
    pos = db.query(Position).filter(Position.id == req.position_id).first()
    if not pos:
        raise HTTPException(status_code=404, detail="Position not found")

    candidates = json.loads(pos.candidates_json or "[]")
    target = req.target_move or pos.best_move or pos.recorded_move
    contrast = req.contrast_move
    if not contrast and len(candidates) >= 2:
        contrast = next((c["move"] for c in candidates if c["move"] != target), None)

    item = BenchmarkItem(
        benchmark_id=benchmark_id,
        position_id=req.position_id,
        framing_mode=req.framing_mode,
        dataset_split=req.dataset_split,
        target_move=target,
        contrast_move=contrast,
        archetype_tags_json=json.dumps(req.archetype_tags),
        gold_checklist_json=json.dumps([g.model_dump() for g in req.gold_checklist]),
        expert_reference_note=req.expert_reference_note,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return _serialize_item(item)


@router.patch("/items/{item_id}")
def update_benchmark_item(item_id: int, req: BenchmarkItemUpdate, db: Session = Depends(get_db)):
    item = db.query(BenchmarkItem).filter(BenchmarkItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Benchmark item not found")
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
    return _serialize_item(item)


@router.delete("/items/{item_id}")
def delete_benchmark_item(item_id: int, db: Session = Depends(get_db)):
    item = db.query(BenchmarkItem).filter(BenchmarkItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Benchmark item not found")
    db.delete(item)
    db.commit()
    return {"deleted": item_id}
