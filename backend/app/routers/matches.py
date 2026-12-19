"""Match upload, curated move picker, optional gnubg analysis, and move validation routes."""

from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from ..db.database import get_db
from ..db.models import Match, Position
from ..db.schemas import ValidateMoveRequest
from ..engine.board import BoardState
from ..engine.gnubg_cli import analyze_position_with_gnubg, is_gnubg_available
from ..engine.moves import apply_move_notation, validate_move_step
from ..parsers.registry import parse_match_file

router = APIRouter(prefix="/api/matches", tags=["matches"])


def _serialize_position(p: Position) -> dict:
    board_dict = json.loads(p.board_json)
    candidates = json.loads(p.candidates_json or "[]")
    top_gap = None
    if len(candidates) >= 2 and candidates[0].get("equity") is not None and candidates[1].get("equity") is not None:
        top_gap = round(abs(float(candidates[0]["equity"]) - float(candidates[1]["equity"])), 3)
    return {
        "id": p.id,
        "match_id": p.match_id,
        "game_num": p.game_num,
        "move_num": p.move_num,
        "player_name": p.player_name,
        "xgid": p.xgid,
        "board": board_dict,
        "dice": p.dice,
        "match_length": p.match_length,
        "away_player": p.away_player,
        "away_opp": p.away_opp,
        "crawford": p.crawford,
        "cube_value": p.cube_value,
        "cube_owner": p.cube_owner,
        "recorded_move": p.recorded_move,
        "best_move": p.best_move,
        "equity_loss": p.equity_loss,
        "top_equity_gap": top_gap,
        "legal_move_count": p.legal_move_count,
        "candidates": candidates,
        "analysis_source": p.analysis_source,
    }


@router.get("/gnubg-status")
def gnubg_status():
    return {"available": is_gnubg_available()}


@router.post("/import")
async def import_match(file: UploadFile = File(...), db: Session = Depends(get_db)):
    data = await file.read()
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

    for pos in parsed.positions:
        db.add(
            Position(
                match_id=match_row.id,
                game_num=pos.game_num,
                move_num=pos.move_num,
                player_name=pos.player_name,
                xgid=pos.xgid,
                board_json=json.dumps(pos.board.to_dict()),
                dice=f"{pos.dice[0]}-{pos.dice[1]}",
                match_length=pos.match_length,
                away_player=pos.away_player,
                away_opp=pos.away_opp,
                crawford=pos.crawford,
                cube_value=pos.cube_value,
                cube_owner=pos.cube_owner,
                recorded_move=pos.recorded_move,
                best_move=pos.best_move,
                equity_loss=pos.equity_loss,
                legal_move_count=pos.legal_move_count,
                candidates_json=json.dumps([c.to_dict() for c in pos.candidates]),
                analysis_source=pos.analysis_source,
            )
        )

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
    positions = (
        db.query(Position)
        .filter(Position.match_id == match_id)
        .order_by(Position.game_num.asc(), Position.move_num.asc())
        .all()
    )
    out = []
    for p in positions:
        if hide_forced and p.legal_move_count <= 1:
            continue
        ser = _serialize_position(p)
        if contact_only and not ser["board"].get("is_contact", True):
            continue
        if min_equity_loss is not None:
            if p.equity_loss is None or p.equity_loss < min_equity_loss:
                continue
        if max_equity_gap is not None:
            gap = ser["top_equity_gap"]
            if gap is None or gap > max_equity_gap:
                continue
        out.append(ser)
    return out


@router.post("/positions/{position_id}/analyze-gnubg")
def analyze_position_gnubg(position_id: int, ply: int = Query(default=2, ge=0, le=3), db: Session = Depends(get_db)):
    pos = db.query(Position).filter(Position.id == position_id).first()
    if not pos:
        raise HTTPException(status_code=404, detail="Position not found")
    board = BoardState.from_dict(json.loads(pos.board_json))
    d_parts = [int(x) for x in pos.dice.split("-") if x.isdigit()]
    dice = (d_parts[0], d_parts[1]) if len(d_parts) == 2 else (0, 0)
    try:
        candidates = analyze_position_with_gnubg(pos.xgid, board, dice, ply=ply)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    pos.candidates_json = json.dumps(candidates)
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
    return _serialize_position(pos)


@router.post("/positions/{position_id}/validate-move")
def validate_position_move(position_id: int, req: ValidateMoveRequest, db: Session = Depends(get_db)):
    pos = db.query(Position).filter(Position.id == position_id).first()
    if not pos:
        raise HTTPException(status_code=404, detail="Position not found")
    board = BoardState.from_dict(json.loads(pos.board_json))
    d_parts = [int(x) for x in pos.dice.split("-") if x.isdigit()]
    dice = (d_parts[0], d_parts[1]) if len(d_parts) == 2 else None
    return validate_move_step(board, req.from_pt, req.to_pt, dice=dice)
