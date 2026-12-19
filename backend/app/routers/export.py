"""Portable JSON/CSV exports and Hamel-style Narrative Error Analysis Findings Report."""

from __future__ import annotations

import csv
import io
import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from ..blinding import require_identities_visible
from ..engine.analysis import compact_candidates, expand_candidates
from ..engine.board import BoardState
from ..db.database import get_db
from ..db.models import Benchmark, BenchmarkItem, FailureMode, Match, Position, ReviewSession
from ..db.schemas import BundleImportRequest
from ..evals.llm_judge import summarize_session_judge_runs
from .analytics import compute_session_analytics

router = APIRouter(prefix="/api/export", tags=["export"])


@router.get("/session/{session_id}/json")
def export_session_json(session_id: int, db: Session = Depends(get_db)):
    session = db.query(ReviewSession).filter(ReviewSession.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Review session not found")
    require_identities_visible(session)
    bm = session.benchmark
    analytics = compute_session_analytics(session, db)
    judge_runs = summarize_session_judge_runs(db, session)
    modes = db.query(FailureMode).filter(FailureMode.benchmark_id == bm.id).all()

    return {
        "schema_version": "2.0-hamel-evals",
        "benchmark": {
            "name": bm.name,
            "description": bm.description,
            "failure_modes": [
                {"code": m.code, "name": m.name, "definition": m.definition, "severity": m.severity}
                for m in modes
            ],
            "items": [
                {
                    "xgid": it.position.xgid,
                    "board": json.loads(it.position.board_json),
                    "dice": it.position.dice,
                    "match_length": it.position.match_length,
                    "away_player": it.position.away_player,
                    "away_opp": it.position.away_opp,
                    "crawford": it.position.crawford,
                    "cube_value": it.position.cube_value,
                    "cube_owner": it.position.cube_owner,
                    "recorded_move": it.position.recorded_move,
                    "best_move": it.position.best_move,
                    "candidates": expand_candidates(
                        it.position.board_state, json.loads(it.position.candidates_json or "[]")
                    ),
                    "framing_mode": it.framing_mode,
                    "dataset_split": it.dataset_split,
                    "target_move": it.target_move,
                    "contrast_move": it.contrast_move,
                    "archetype_tags": json.loads(it.archetype_tags_json or "[]"),
                    "gold_checklist": json.loads(it.gold_checklist_json or "[]"),
                    "expert_reference_note": it.expert_reference_note,
                }
                for it in bm.items
            ],
        },
        "session": {
            "id": session.id,
            "name": session.name,
            "reveal_policy": session.reveal_policy,
            "status": session.status,
            "traces": [
                {
                    "blind_alias": r.blind_alias,
                    "model_provider": r.response.run.model_provider,
                    "model_id": r.response.run.model_label,
                    "prompt_mode": r.response.run.prompt_mode,
                    "board_rep": r.response.run.board_rep,
                    "sample_index": r.response.sample_index,
                    "move_choice": json.loads(r.response.move_choice_json) if r.response.move_choice_json else None,
                    "xgid": r.response.benchmark_item.position.xgid,
                    "dataset_split": r.response.benchmark_item.dataset_split,
                    "verdict": r.verdict,
                    "code_eval_passed": r.response.code_eval_passed,
                    "open_coding_note": r.open_coding_note,
                    "non_model_issue": r.non_model_issue,
                    "failure_mode_ids": json.loads(r.failure_mode_ids_json or "[]"),
                    "checked_concepts": json.loads(r.checked_concepts_json or "[]"),
                    "rank_order": r.rank_order,
                    "tokens_per_sec": r.response.tokens_per_sec,
                    "cost_usd": r.response.cost_usd,
                    "annotations": [
                        {"selected_text": a.selected_text, "category": a.category, "comment": a.comment}
                        for a in r.annotations
                    ],
                }
                for r in session.reviews
            ],
        },
        "analytics": analytics,
        "judge_runs": judge_runs,
    }


def _move_choice_cells(raw: str | None) -> list:
    mc = json.loads(raw) if raw else None
    if not mc:
        return ["", "", ""]
    loss = mc.get("equity_loss")
    return [mc.get("chosen") or "", mc.get("status") or "", "" if loss is None else loss]


@router.get("/session/{session_id}/csv", response_class=PlainTextResponse)
def export_session_csv(session_id: int, db: Session = Depends(get_db)):
    session = db.query(ReviewSession).filter(ReviewSession.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Review session not found")
    require_identities_visible(session)

    judge_runs = summarize_session_judge_runs(db, session)
    latest_jr = judge_runs[0] if judge_runs else None
    latest_verdicts = {
        v["review_id"]: v for v in (latest_jr["verdicts"] if latest_jr else [])
    }

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "review_id", "blind_alias", "model_provider", "model_id", "prompt_mode", "board_rep",
        "dataset_split", "xgid", "dice", "target_move", "verdict", "code_eval_passed",
        "non_model_issue", "failure_mode_ids", "checked_concepts_count", "rank_order",
        "tokens_per_sec", "latency_ms", "cost_usd", "open_coding_note",
        "latest_judge_verdict", "latest_judge_model", "latest_judge_reasoning", "sample_index",
        "framing_mode", "chosen_move", "move_status", "equity_loss",
    ])
    for r in session.reviews:
        resp = r.response
        run = resp.run
        item = resp.benchmark_item
        jv = latest_verdicts.get(r.id)
        writer.writerow([
            r.id, r.blind_alias, run.model_provider, run.model_label, run.prompt_mode, run.board_rep,
            item.dataset_split, item.position.xgid, item.position.dice,
            item.resolved_target,
            r.verdict or "", resp.code_eval_passed, r.non_model_issue,
            r.failure_mode_ids_json, len(json.loads(r.checked_concepts_json or "[]")),
            r.rank_order or "", resp.tokens_per_sec, resp.latency_ms, resp.cost_usd,
            r.open_coding_note,
            (jv.get("judge_verdict") or "") if jv else "",
            latest_jr["judge_model_id"] if (jv and latest_jr) else "",
            (jv.get("reasoning") or "") if jv else "",
            resp.sample_index,
            run.framing_mode,
            *_move_choice_cells(resp.move_choice_json),
        ])
    return PlainTextResponse(buf.getvalue(), media_type="text/csv")


@router.get("/session/{session_id}/narrative.md", response_class=PlainTextResponse)
def export_narrative_report(session_id: int, db: Session = Depends(get_db)):
    """
    Generate a Hamel-style Narrative Error Analysis Findings Report telling the story
    of discovered failure modes, frequencies, concrete trace examples, and next fixes.
    """
    session = db.query(ReviewSession).filter(ReviewSession.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Review session not found")
    require_identities_visible(session)
    data = compute_session_analytics(session, db)
    judge_runs = summarize_session_judge_runs(db, session)

    lines = [
        f"# Backgammon LLM Error Analysis Report — {session.name}",
        "",
        f"- **Traces Reviewed:** {data['labeled_traces']} / {data['total_traces']}",
        f"- **Non-Model / Prompt Issues Logged:** {data['non_model_issue_count']}",
        "",
        "## 1. Pass-All Leaderboard (Binary Outcomes)",
        "",
        "| Model | Provider | Prompt Mode | Board Rep | Human Pass % | Blocker Pass-All % | Full Pass-All % | Code-Eval Pass % | Concepts Hit % | Speed (tok/s) | Cost/100 |",
        "| :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in data["leaderboard"]:
        lines.append(
            f"| `{row['model_id']}` | {row['provider']} | {row['prompt_mode']} | {row['board_rep']} | "
            f"{row['human_pass_rate']}% | **{row['blocker_pass_all_rate']}%** | {row['full_pass_all_rate']}% | "
            f"{row['code_eval_pass_rate']}% | {row['concepts_hit_pct']}% | {row['avg_tps']} | ${row['cost_per_100_usd']:.3f} |"
        )

    lines.extend(["", "## 2. Top Emergent Failure Modes (Axial Coding Pareto)", ""])
    if data["failure_pareto"]:
        for fm in data["failure_pareto"]:
            lines.append(f"- **{fm['name']}** (`{fm['code']}`, *{fm['severity']}*): **{fm['count']} trace(s)**")
    else:
        lines.append("- No axial failure modes defined yet. Cluster your Open Coding notes in the Axial Coding Studio.")

    lines.extend(["", "## 3. Deterministic Code-Based Evaluator Validation (TPR / TNR)", ""])
    all_val = data["evaluator_validation"]["all"]
    lines.append(
        f"- **Overall TPR (Failure Recall):** `{all_val['tpr']}%` (TP={all_val['tp']}, FN={all_val['fn']})"
        if all_val["tpr"] is not None
        else "- **Overall TPR:** N/A (label failed traces first)"
    )
    lines.append(
        f"- **Overall TNR (Pass Specificity):** `{all_val['tnr']}%` (TN={all_val['tn']}, FP={all_val['fp']})"
        if all_val["tnr"] is not None
        else "- **Overall TNR:** N/A (label passing traces first)"
    )

    lines.extend(["", "## 4. Binary LLM-as-Judge Validation (TPR / TNR & Disagreements)", ""])
    if judge_runs:
        for jr in judge_runs[:5]:
            all_v = jr["validation"]["all"]
            dev_v = jr["validation"]["dev"]
            comb_v = jr["combined_validation"]["all"]
            tpr_s = f"{all_v['tpr']}%" if all_v["tpr"] is not None else "N/A"
            tnr_s = f"{all_v['tnr']}%" if all_v["tnr"] is not None else "N/A"
            dev_tpr_s = f"{dev_v['tpr']}%" if dev_v["tpr"] is not None else "N/A"
            dev_tnr_s = f"{dev_v['tnr']}%" if dev_v["tnr"] is not None else "N/A"
            comb_tpr_s = f"{comb_v['tpr']}%" if comb_v["tpr"] is not None else "N/A"
            comb_tnr_s = f"{comb_v['tnr']}%" if comb_v["tnr"] is not None else "N/A"
            lines.append(
                f"### {jr['name']} (`{jr['failure_mode_code']}` · `{jr['judge_provider']}` · "
                f"train few-shot={jr['few_shot_count']} · cost=${jr['total_cost_usd']:.4f})"
            )
            lines.append(
                f"- **Judge (All):** TPR `{tpr_s}` (TP={all_v['tp']}, FN={all_v['fn']}) | "
                f"TNR `{tnr_s}` (TN={all_v['tn']}, FP={all_v['fp']})"
            )
            lines.append(
                f"- **Judge (Dev hold-out):** TPR `{dev_tpr_s}` | TNR `{dev_tnr_s}`"
            )
            lines.append(
                f"- **Combined (Code + Judge, All):** TPR `{comb_tpr_s}` | TNR `{comb_tnr_s}`"
            )
            disagreements = all_v.get("disagreements") or []
            if disagreements:
                lines.append(f"- **Top Disagreements ({len(disagreements)}):**")
                for d in disagreements[:4]:
                    lines.append(
                        f"  - `[{d['type']}]` `{d['model_id']}` ({d['dataset_split']}) — "
                        f"Human `{d['human_verdict'].upper()}` vs Judge `{(d['judge_verdict'] or '').upper()}`: "
                        f"{d['judge_reasoning']}"
                    )
            lines.append("")
    else:
        lines.append("- No LLM-as-Judge runs recorded yet. Configure a binary judge in the Analytics Lab.")

    lines.extend(["", "## 5. Representative Open-Coding Failure Notes", ""])
    fail_notes = [r for r in session.reviews if r.verdict == "fail" and r.open_coding_note.strip()][:8]
    if fail_notes:
        for r in fail_notes:
            lines.append(
                f"- **{r.response.run.model_label}** ({r.response.run.prompt_mode} / {r.response.run.board_rep} / "
                f"prompt {r.response.run.prompt_label}, "
                f"Dice `{r.response.benchmark_item.position.dice}`): {r.open_coding_note.strip()}"
            )
    else:
        lines.append("- No failed trace open-coding notes recorded yet.")

    return PlainTextResponse("\n".join(lines) + "\n", media_type="text/markdown")


@router.post("/import-bundle")
def import_benchmark_bundle(req: BundleImportRequest, db: Session = Depends(get_db)):
    b_data = req.bundle.get("benchmark")
    if not b_data:
        raise HTTPException(status_code=400, detail="Bundle missing 'benchmark' object")

    bm = Benchmark(name=b_data.get("name", "Imported Benchmark"), description=b_data.get("description", ""))
    db.add(bm)
    db.flush()

    m = Match(filename=f"{bm.name}.bundle.json", format="bundle", player_a="You", player_b="Opponent")
    db.add(m)
    db.flush()

    for fm in b_data.get("failure_modes", []):
        db.add(
            FailureMode(
                benchmark_id=bm.id,
                code=fm["code"],
                name=fm["name"],
                definition=fm.get("definition", ""),
                severity=fm.get("severity", "blocker"),
            )
        )

    for idx, it in enumerate(b_data.get("items", []), start=1):
        pos = Position(
            match_id=m.id,
            game_num=1,
            move_num=idx,
            xgid=it["xgid"],
            board_json=json.dumps(it["board"]),
            dice=it["dice"],
            match_length=int(it.get("match_length", 0)),
            away_player=int(it.get("away_player", 0)),
            away_opp=int(it.get("away_opp", 0)),
            crawford=bool(it.get("crawford", False)),
            cube_value=int(it.get("cube_value", 1)),
            cube_owner=int(it.get("cube_owner", 0)),
            recorded_move=it.get("recorded_move", "Cannot move"),
            best_move=it.get("best_move"),
            candidates_json=json.dumps(
                compact_candidates(BoardState.from_dict(it["board"]), it.get("candidates", []))
            ),
            analysis_source="bundle",
        )
        db.add(pos)
        db.flush()
        db.add(
            BenchmarkItem(
                benchmark_id=bm.id,
                position_id=pos.id,
                framing_mode=it.get("framing_mode", "contrast"),
                dataset_split=it.get("dataset_split", "dev"),
                target_move=it.get("target_move"),
                contrast_move=it.get("contrast_move"),
                archetype_tags_json=json.dumps(it.get("archetype_tags", [])),
                gold_checklist_json=json.dumps(it.get("gold_checklist", [])),
                expert_reference_note=it.get("expert_reference_note", ""),
            )
        )

    db.commit()
    return {"benchmark_id": bm.id, "imported_items": len(b_data.get("items", []))}
