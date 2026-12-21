"""Match upload, curated move picker, optional gnubg analysis, and move validation routes."""

from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from ..config import settings
from ..db.database import get_db
from ..db.models import Match, Position
from ..db.queries import get_or_404
from ..db.rows import imported_position_row
from ..db.schemas import ValidateMoveRequest
from ..db.serializers import serialize_position, top_equity_gap
from ..engine.analysis import compact_candidates
from ..engine.gnubg_cli import analyze_position_with_gnubg, is_gnubg_available
from ..engine.moves import apply_move_notation, validate_move_step
from ..parsers.registry import parse_match_file

router = APIRouter(prefix="/api/matches", tags=["matches"])


@router.get("/gnubg-status")
def gnubg_status():
    return {"available": is_gnubg_available()}


@router.post("/import")
def import_match(file: UploadFile = File(...), db: Session = Depends(get_db)):
    # Sync on purpose: FastAPI runs it in a worker thread, so parsing a large match never stalls the loop.
    data = file.file.read()
    filename = file.filename or "upload.mat"
    try:
        parsed = parse_match_file(data, filename)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse {filename}: {exc}")

    match_row = Match(
        filename=parsed.filename,
        format=parsed.format,
        player_a=parsed.player_a,
        player_b=parsed.player_b,
        match_length=parsed.match_length,
        raw_metadata_json=json.dumps(parsed.raw_metadata),
    )
    db.add(match_row)
    db.flush()

    db.add_all(imported_position_row(match_row.id, pos) for pos in parsed.positions)
    db.commit()
    db.refresh(match_row)
    return {
        "id": match_row.id,
        "filename": match_row.filename,
        "format": match_row.format,
        "player_a": match_row.player_a,
        "player_b": match_row.player_b,
        "match_length": match_row.match_length,
        "position_count": len(parsed.positions),
        # Records the .xg parser could not read, by type (e.g. {"move": 2}); empty when everything was read.
        "skipped_records": parsed.raw_metadata.get("skipped_records", {}),
    }


@router.get("")
def list_matches(db: Session = Depends(get_db)):
    rows = db.query(Match).order_by(Match.imported_at.desc()).all()
    return [
        {
            "id": m.id,
            "filename": m.filename,
            "format": m.format,
            "player_a": m.player_a,
            "player_b": m.player_b,
            "match_length": m.match_length,
            "imported_at": m.imported_at.isoformat(),
            "position_count": len(m.positions),
        }
        for m in rows
    ]


@router.get("/{match_id}/positions")
def list_match_positions(
    match_id: int,
    hide_forced: bool = Query(default=True),
    min_equity_loss: Optional[float] = Query(default=None),
    max_equity_gap: Optional[float] = Query(default=None),
    contact_only: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    q = db.query(Position).filter(Position.match_id == match_id)
    if hide_forced:
        q = q.filter(Position.legal_move_count > 1)
    if min_equity_loss is not None:
        q = q.filter(Position.equity_loss >= min_equity_loss)  # unknown (NULL) losses never match

    def wanted(p: Position) -> bool:
        if contact_only and not json.loads(p.board_json).get("is_contact", True):
            return False
        if max_equity_gap is not None:
            gap = top_equity_gap(json.loads(p.candidates_json or "[]"))
            return gap is not None and gap <= max_equity_gap
        return True

    rows = q.order_by(Position.game_num.asc(), Position.move_num.asc()).all()
    # The picker draws only the position itself, so the board after each candidate is left out.
    return [serialize_position(p, candidate_boards=False) for p in rows if wanted(p)]


@router.post("/positions/{position_id}/analyze-gnubg")
def analyze_position_gnubg(
    position_id: int, ply: Optional[int] = Query(default=None, ge=0, le=3), db: Session = Depends(get_db)
):
    pos = get_or_404(db, Position, position_id, "Position")
    ply = settings.gnubg.ply if ply is None else ply
    board = pos.board_state
    dice = pos.dice_pair or (0, 0)
    try:
        candidates = analyze_position_with_gnubg(pos.xgid, board, dice, ply=ply)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    pos.candidates_json = json.dumps(compact_candidates(board, candidates))
    pos.analysis_source = f"gnubg_{ply}ply"
    if candidates:
        pos.best_move = candidates[0]["move"]
        matched = next((c for c in candidates if c["move"] == pos.recorded_move), None)
        if matched is None and pos.recorded_move:
            rec_board, _ = apply_move_notation(board, pos.recorded_move)
            matched = next(
                (
                    c
                    for c in candidates
                    if c.get("resulting_board", {}).get("points") == rec_board.points
                ),
                None,
            )
        if matched and matched.get("diff") is not None:
            pos.equity_loss = round(abs(float(matched["diff"])), 3)
    db.commit()
    db.refresh(pos)
    return serialize_position(pos)


@router.post("/positions/{position_id}/validate-move")
def validate_position_move(position_id: int, req: ValidateMoveRequest, db: Session = Depends(get_db)):
    pos = get_or_404(db, Position, position_id, "Position")
    return validate_move_step(pos.board_state, req.from_pt, req.to_pt, dice=pos.dice_pair)
