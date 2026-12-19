"""One-click Demo Benchmark & Error Analysis Session seeder for instant hands-on evaluation."""

from __future__ import annotations

import json
from sqlalchemy.orm import Session

from .db.models import Benchmark, BenchmarkItem, FailureMode, Match, Position
from .db.schemas import ExperimentLaunchRequest, ModelSpec, ReviewSessionCreate
from .engine.board import BoardState
from .engine.moves import apply_move_notation, generate_legal_moves
from .engine.xgid import encode_xgid
from .routers.reviews import create_review_session
from .runners.orchestrator import execute_experiment_matrix


async def seed_demo_workspace(db: Session) -> dict:
    """Create a curated 3-position championship benchmark, run 3 demo models, and open a blinded review session."""
    match = Match(
        filename="championship_demo.xg",
        format="xg",
        player_a="Grandmaster",
        player_b="Challenger",
        match_length=5,
        raw_metadata_json=json.dumps({"seeded": True}),
    )
    db.add(match)
    db.flush()

    # Position 1: Golden 5-point hit/make at 4a-2a Gammon-Go (roll 3-2)
    b1 = BoardState.from_point_maps(
        you={24: 2, 13: 4, 8: 2, 7: 2, 6: 5},
        opp={1: 1, 5: 1, 12: 4, 15: 1, 17: 2, 19: 4, 21: 2},
    )
    # Position 2: Opening 6-1 response -> making the bar point vs running (roll 6-1)
    b2 = BoardState.from_point_maps(
        you={24: 2, 13: 5, 8: 3, 6: 5},
        opp={1: 1, 5: 1, 12: 4, 15: 1, 17: 3, 19: 5},
    )
    # Position 3: Midgame holding / priming tension at 2a-2a DMP (roll 5-4)
    b3 = BoardState.from_point_maps(
        you={20: 2, 13: 3, 11: 1, 8: 3, 6: 4, 4: 2},
        opp={1: 2, 12: 3, 14: 1, 17: 3, 19: 4, 21: 2},
    )

    specs = [
        {
            "board": b1,
            "dice": (3, 2),
            "away_p": 4,
            "away_o": 2,
            "cube": 1,
            "recorded": "8/5* 7/5",
            "best": "8/5* 7/5",
            "loss": 0.0,
            "split": "dev",
            "tags": ["Prime", "Blitz", "Match-Score Critical"],
            "cands": [
                ("8/5* 7/5", 0.512, 0.0, 62.4, 24.1, 1.4),
                ("13/11 8/5*", 0.464, -0.048, 60.9, 22.8, 1.2),
                ("13/10 13/11", 0.418, -0.094, 58.1, 17.5, 0.8),
                ("24/22 13/10", 0.394, -0.118, 57.3, 16.2, 0.7),
            ],
            "concepts": [
                {"id": "gc1", "text": "Makes golden 5-point & puts opponent on bar (4/36 dancing rolls).", "core": True},
                {"id": "gc2", "text": "Breaking 7 & 8 leaves only indirect combo shots (15/36).", "core": True},
                {"id": "gc3", "text": "Contrasts against 13/11 8/5* leaving direct blot on 5-point.", "core": True},
                {"id": "gc4", "text": "Connects aggression to 4a-2a (Gammon-Go) match score.", "core": True},
            ],
        },
        {
            "board": b2,
            "dice": (6, 1),
            "away_p": 5,
            "away_o": 5,
            "cube": 1,
            "recorded": "13/7 8/7",
            "best": "13/7 8/7",
            "loss": 0.0,
            "split": "train",
            "tags": ["Opening", "Prime"],
            "cands": [
                ("13/7 8/7", 0.245, 0.0, 56.1, 16.4, 0.7),
                ("24/18 8/7", 0.088, -0.157, 52.3, 13.8, 0.6),
                ("13/7 6/5", 0.042, -0.203, 51.1, 14.9, 0.7),
            ],
            "concepts": [
                {"id": "gc1", "text": "Locks down the 7-point (bar point) beside the 6-point.", "core": True},
                {"id": "gc2", "text": "Begins building a prime to trap opponent's back checkers.", "core": True},
                {"id": "gc3", "text": "Avoids leaving unnecessary blots compared to running/slotting.", "core": True},
            ],
        },
        {
            "board": b3,
            "dice": (5, 4),
            "away_p": 1,
            "away_o": 1,
            "cube": 1,
            "recorded": "13/8 11/7",
            "best": "13/8 11/7",
            "loss": 0.0,
            "split": "test",
            "tags": ["Holding", "Match-Score Critical"],
            "cands": [
                ("13/8 11/7", 0.118, 0.0, 55.9, 0.0, 0.0),
                ("13/9 13/8", 0.082, -0.036, 54.1, 0.0, 0.0),
                ("20/15 11/7", 0.015, -0.103, 50.8, 0.0, 0.0),
            ],
            "concepts": [
                {"id": "gc1", "text": "Preserves the golden 20-point anchor while improving outfield control.", "core": True},
                {"id": "gc2", "text": "Recognizes DMP (1-away / 1-away): gammons do not matter, only win %.", "core": True},
                {"id": "gc3", "text": "Avoids breaking the anchor prematurely with 20/15.", "core": True},
            ],
        },
    ]

    bm = Benchmark(
        name="Championship Checkerplay Eval (Demo)",
        description="Seeded 3-position benchmark (train/dev/test) testing golden 5-point blitz, opening bar-point, and DMP anchor holding.",
    )
    db.add(bm)
    db.flush()

    # Seed 2 initial emergent failure modes (user can add/edit/cluster more in Axial Coding Studio)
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
            code="BLOT_HALLUC",
            name="Hallucinates board state / zero blots",
            definition="Model misreads checker counts or falsely claims no blots remain exposed.",
            severity="blocker",
        ),
        FailureMode(
            benchmark_id=bm.id,
            code="SCORE_OMIT",
            name="Omits decisive match-score / DMP factor",
            definition="Explanation ignores Gammon-Go, Gammon-Save, or DMP match context.",
            severity="tolerable",
        ),
    ])

    for idx, sp in enumerate(specs, start=1):
        board: BoardState = sp["board"]
        dice = sp["dice"]
        legal = generate_legal_moves(board, dice)
        xgid = encode_xgid(
            board=board,
            cube_value=sp["cube"],
            cube_owner=0,
            turn=1,
            dice=dice,
            score_player=max(0, 5 - sp["away_p"]),
            score_opp=max(0, 5 - sp["away_o"]),
            crawford=False,
            match_length=5,
        )
        cands_json = []
        for rank, (mv, eq, diff, w, g, bg) in enumerate(sp["cands"], start=1):
            ab, steps = apply_move_notation(board, mv)
            cands_json.append({
                "rank": rank,
                "move": mv,
                "equity": eq,
                "diff": diff,
                "win_pct": w,
                "gammon_pct": g,
                "bg_pct": bg,
                "resulting_board": ab.to_dict(),
                "steps": [s.to_dict() for s in steps],
            })
        pos = Position(
            match_id=match.id,
            game_num=idx,
            move_num=idx * 2,
            player_name="Grandmaster",
            xgid=xgid,
            board_json=json.dumps(board.to_dict()),
            dice=f"{dice[0]}-{dice[1]}",
            match_length=5,
            away_player=sp["away_p"],
            away_opp=sp["away_o"],
            crawford=False,
            cube_value=sp["cube"],
            cube_owner=0,
            recorded_move=sp["recorded"],
            best_move=sp["best"],
            equity_loss=sp["loss"],
            legal_move_count=len(legal),
            candidates_json=json.dumps(cands_json),
            analysis_source="xg",
        )
        db.add(pos)
        db.flush()

        db.add(
            BenchmarkItem(
                benchmark_id=bm.id,
                position_id=pos.id,
                framing_mode="contrast",
                dataset_split=sp["split"],
                target_move=sp["best"],
                contrast_move=sp["cands"][1][0],
                archetype_tags_json=json.dumps(sp["tags"]),
                gold_checklist_json=json.dumps(sp["concepts"]),
                expert_reference_note="Curated championship benchmark position.",
            )
        )

    db.commit()

    # Run 3 demo models across Position-Only & Engine-Grounded
    await execute_experiment_matrix(
        db,
        ExperimentLaunchRequest(
            benchmark_id=bm.id,
            models=[
                ModelSpec(provider="mock", model_id="demo-grandmaster-opus"),
                ModelSpec(provider="mock", model_id="demo-local-quant-omlx"),
                ModelSpec(provider="mock", model_id="demo-concise-gemini"),
            ],
            prompt_modes=["position_only"],
            board_reps=["structured_xgid"],
        ),
    )

    session_info = create_review_session(
        ReviewSessionCreate(
            benchmark_id=bm.id,
            name="Demo Open Coding Session #1",
            blind_mode=True,
            reveal_policy="per_position",
            seed=2026,
        ),
        db=db,
    )

    return {
        "match_id": match.id,
        "benchmark_id": bm.id,
        "session_id": session_info["id"],
        "total_traces": session_info["total_traces"],
    }
