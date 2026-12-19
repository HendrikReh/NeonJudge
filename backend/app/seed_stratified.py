"""Loader for the version-controlled 18-position GNU Backgammon 2-ply stratified checkerplay benchmark."""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy.orm import Session

from .db.models import Benchmark, BenchmarkItem, FailureMode, Match, Position
from .engine.moves import apply_move_notation, generate_legal_moves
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

    # Initial emergent taxonomy starter seeds (editable/expandable in Axial Coding Studio)
    db.add_all([
        FailureMode(
            benchmark_id=bm.id,
            code="ILLEGAL_MOVE",
            name="Suggests illegal or blocked move",
            definition="Model proposes or compares against a move blocked by opponent or impossible for the roll.",
            severity="blocker",
        ),
        FailureMode(
            benchmark_id=bm.id,
            code="BOARD_HALLUC",
            name="Hallucinates board state / checker count",
            definition="Model misreads checker locations, bar occupancy, or falsely claims zero blots/shots.",
            severity="blocker",
        ),
        FailureMode(
            benchmark_id=bm.id,
            code="PIP_RACE_FLIP",
            name="Reverses pip-race lead/deficit",
            definition="Model states the player is ahead in the pip race when behind (or vice versa), or miscomputes pip totals.",
            severity="blocker",
        ),
        FailureMode(
            benchmark_id=bm.id,
            code="SCORE_BLIND",
            name="Ignores decisive match-score / DMP / Crawford factor",
            definition="Explanation omits or contradicts Gammon-Go, Gammon-Save, Crawford, or DMP match-score implications.",
            severity="tolerable",
        ),
    ])

    split_counts = {"train": 0, "dev": 0, "test": 0}
    for idx, item in enumerate(items, start=1):
        xp = decode_xgid(item["xgid"])
        board = xp.board
        dice = (int(item["dice"][0]), int(item["dice"][1]))
        legal = generate_legal_moves(board, dice)

        cands_enriched = []
        for c in item["candidates"]:
            after_b, steps = apply_move_notation(board, c["move"])
            cands_enriched.append({
                "rank": c["rank"],
                "move": c["move"],
                "equity": c.get("equity"),
                "diff": c.get("diff"),
                "win_pct": c.get("win_pct"),
                "gammon_pct": c.get("gammon_pct"),
                "bg_pct": c.get("bg_pct"),
                "resulting_board": after_b.to_dict(),
                "steps": [s.to_dict() for s in steps],
            })

        pos = Position(
            match_id=match.id,
            game_num=idx,
            move_num=1,
            player_name="On Roll",
            xgid=item["xgid"],
            board_json=json.dumps(board.to_dict()),
            dice=f"{dice[0]}-{dice[1]}",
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
            candidates_json=json.dumps(cands_enriched),
            analysis_source=item.get("analysis_source", "gnubg_2ply"),
        )
        db.add(pos)
        db.flush()

        split = item["split"]
        if split in split_counts:
            split_counts[split] += 1

        db.add(
            BenchmarkItem(
                benchmark_id=bm.id,
                position_id=pos.id,
                framing_mode="contrast",
                dataset_split=split,
                target_move=item["best_move"],
                contrast_move=item.get("contrast_move"),
                archetype_tags_json=json.dumps(item.get("tags", [])),
                gold_checklist_json=json.dumps(item.get("gold_checklist", [])),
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
