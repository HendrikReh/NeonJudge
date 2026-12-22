"""Loader for the version-controlled 18-position GNU Backgammon 2-ply stratified checkerplay benchmark."""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy.orm import Session

from .db.models import Benchmark, Match
from .db.rows import benchmark_item_row, position_row, starter_failure_modes
from .engine.analysis import candidate_from_notation
from .engine.moves import generate_legal_moves
from .engine.xgid import decode_xgid

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_STRATIFIED_FIXTURE = _REPO_ROOT / "sample_data" / "stratified_checkerplay_benchmark.json"
XG_V2_STRATIFIED_FIXTURE = _REPO_ROOT / "sample_data" / "stratified_xg_blunders_v2.json"


def load_stratified_benchmark_fixture(path: Path | None = None) -> dict:
    fixture_path = path or DEFAULT_STRATIFIED_FIXTURE
    return json.loads(fixture_path.read_text(encoding="utf-8"))


def seed_stratified_benchmark(db: Session, fixture_path: Path | None = None) -> dict:
    """Import an 18-position train/dev/test stratified checkerplay benchmark into SQLite."""
    resolved_path = fixture_path or DEFAULT_STRATIFIED_FIXTURE
    payload = load_stratified_benchmark_fixture(resolved_path)
    items = payload["items"]

    match_len = int(items[0].get("match_length", 7)) if items else 7
    match = Match(
        filename=resolved_path.name,
        format="xg",
        player_a="Benchmark",
        player_b="Opponent",
        match_length=match_len,
        raw_metadata_json=json.dumps({
            "seeded": True,
            "engine": payload.get("engine", "GNU Backgammon 2-ply"),
            "splits": payload.get("splits", {}),
        }),
    )
    db.add(match)
    db.flush()

    bm = Benchmark(
        name=payload["name"],
        description=payload["description"],
    )
    db.add(bm)
    db.flush()

    db.add_all(starter_failure_modes(bm.id))

    split_counts = {"train": 0, "dev": 0, "test": 0}
    for idx, item in enumerate(items, start=1):
        xp = decode_xgid(item["xgid"])
        board = xp.board
        dice = (int(item["dice"][0]), int(item["dice"][1]))
        legal = generate_legal_moves(board, dice)

        cands_enriched = [
            candidate_from_notation(
                board,
                c["rank"],
                c["move"],
                **{k: c.get(k) for k in ("equity", "diff", "win_pct", "gammon_pct", "bg_pct")},
            ).to_dict()
            for c in item["candidates"]
        ]

        pos = position_row(
            match.id,
            board=board,
            dice=dice,
            candidates=cands_enriched,
            game_num=idx,
            move_num=1,
            player_name="On Roll",
            xgid=item["xgid"],
            match_length=int(item["match_length"]),
            away_player=int(item["away_player"]),
            away_opp=int(item["away_opp"]),
            crawford=bool(item["crawford"]),
            cube_value=int(item["cube_value"]),
            cube_owner=int(item["cube_owner"]),
            recorded_move=item["recorded_move"],
            best_move=item["best_move"],
            equity_loss=item.get("equity_loss", 0.0),
            legal_move_count=len(legal),
            analysis_source=item.get("analysis_source", "gnubg_2ply"),
        )
        split = item["split"]
        if split in split_counts:
            split_counts[split] += 1

        db.add(
            benchmark_item_row(
                bm.id,
                pos,
                dataset_split=split,
                target_move=item["best_move"],
                contrast_move=item.get("contrast_move"),
                archetype_tags=item.get("tags", []),
                gold_checklist=item.get("gold_checklist", []),
                expert_reference_note=item.get("expert_reference_note", ""),
            )
        )

    db.commit()
    return {
        "match_id": match.id,
        "benchmark_id": bm.id,
        "name": bm.name,
        "item_count": len(items),
        "splits": split_counts,
    }


def seed_xg_v2_benchmark(db: Session) -> dict:
    """Import the 18-position Real eXtremeGammon Blunders v2 benchmark into SQLite."""
    return seed_stratified_benchmark(db, fixture_path=XG_V2_STRATIFIED_FIXTURE)
