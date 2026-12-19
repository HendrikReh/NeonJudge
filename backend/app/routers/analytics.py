"""
Hamel-aligned Analytics Router:
- Pass-All Leaderboard (Human Pass %, Blocker Pass-All %, Full Pass-All %, Code-Eval Pass %, Concepts Hit %)
- Emergent Failure Mode Pareto & Matrix
- Prompt Mode (Position-Only vs Engine-Grounded) & Board Representation Ablations
- Automated Evaluator Validation (TPR / TNR + Confusion Matrix + Disagreements) by Train/Dev/Test split
"""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Dict, List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db.database import get_db
from ..blinding import blind_session_analytics
from ..db.models import FailureMode, ReviewSession
from ..evals.metrics import ConfusionMatrices, normalize_split, pct, rate_ci
from ..evals.move_choice import BLUNDER_THRESHOLD

_TALLIES = (
    "total", "labeled", "human_pass", "code_pass", "blocker_pass_all", "full_pass_all",
    "mc_total", "mc_blunder",
)

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


def compute_session_analytics(session: ReviewSession, db: Session) -> dict:
    modes = (
        db.query(FailureMode)
        .filter(FailureMode.benchmark_id == session.benchmark_id)
        .order_by(FailureMode.id.asc())
        .all()
    )
    mode_by_id = {m.id: m for m in modes}

    # Grouping buckets
    model_buckets: Dict[tuple, dict] = {}
    rep_buckets: Dict[str, dict] = {}
    prompt_mode_buckets: Dict[str, dict] = {}
    prompt_version_buckets: Dict[str, dict] = {}
    archetype_buckets: Dict[str, Dict[str, dict]] = defaultdict(dict)
    failure_counts_global: Dict[int, int] = defaultdict(int)
    failure_counts_by_model: Dict[str, Dict[int, int]] = defaultdict(lambda: defaultdict(int))
    code_check_stats: Dict[str, dict] = {}
    non_model_issues = 0

    # Code evals as a predictor of human FAIL, per split (Positive = error present)
    code_cm = ConfusionMatrices()

    def ensure_bucket(container: dict, key, meta: dict) -> dict:
        if key not in container:
            container[key] = {
                **meta,
                "total": 0,
                "labeled": 0,
                "human_pass": 0,
                "code_pass": 0,
                "blocker_pass_all": 0,
                "full_pass_all": 0,
                "wins": 0,
                "concepts_hit": 0,
                "concepts_total": 0,
                "tps_sum": 0.0,
                "latency_sum": 0,
                "cost_sum": 0.0,
                # Blind move selection (choose_move responses only)
                "mc_total": 0,
                "mc_scored": 0,
                "mc_best": 0,
                "mc_blunder": 0,
                "mc_illegal": 0,
                "mc_missing": 0,
                "mc_loss_sum": 0.0,
                "per_item": {},
            }
        return container[key]

    for rev in session.reviews:
        resp = rev.response
        run = resp.run
        item = resp.benchmark_item
        split = normalize_split(item.dataset_split)
        checklist = json.loads(item.gold_checklist_json or "[]")
        checked = json.loads(rev.checked_concepts_json or "[]")
        fm_ids: List[int] = json.loads(rev.failure_mode_ids_json or "[]")
        code_eval = json.loads(resp.code_eval_json or "{}")
        code_ok = bool(resp.code_eval_passed)
        move_choice = json.loads(resp.move_choice_json) if resp.move_choice_json else None

        if rev.non_model_issue:
            non_model_issues += 1

        blocker_fails = sum(
            1 for fid in fm_ids if fid in mode_by_id and mode_by_id[fid].severity == "blocker"
        )
        human_ok = rev.verdict == "pass"
        is_labeled = rev.verdict is not None
        blocker_pass_all = is_labeled and human_ok and code_ok and blocker_fails == 0
        full_pass_all = blocker_pass_all and len(fm_ids) == 0

        # Track per-code-check pass rates
        for chk in code_eval.get("checks", []):
            cid = chk["id"]
            if cid not in code_check_stats:
                code_check_stats[cid] = {"id": cid, "name": chk.get("name", cid), "passed": 0, "total": 0}
            code_check_stats[cid]["total"] += 1
            if chk.get("passed"):
                code_check_stats[cid]["passed"] += 1

        # Track failure mode counts
        for fid in fm_ids:
            failure_counts_global[fid] += 1
            failure_counts_by_model[run.model_label][fid] += 1

        # Update model / prompt_mode / board_rep / archetype buckets
        # Framing is part of the configuration: explaining a given play and finding one are different tasks.
        m_key = (run.model_provider, run.model_label, run.prompt_mode, run.board_rep, run.framing_mode, run.prompt_label)
        b_list = [
            ensure_bucket(
                model_buckets,
                m_key,
                {
                    "provider": run.model_provider,
                    "model_id": run.model_label,
                    "prompt_mode": run.prompt_mode,
                    "board_rep": run.board_rep,
                    "framing_mode": run.framing_mode,
                    "prompt_label": run.prompt_label,
                },
            ),
            ensure_bucket(rep_buckets, run.board_rep, {"board_rep": run.board_rep}),
            ensure_bucket(prompt_mode_buckets, run.prompt_mode, {"prompt_mode": run.prompt_mode}),
            ensure_bucket(prompt_version_buckets, run.prompt_label, {"prompt_label": run.prompt_label}),
        ]
        tags = json.loads(item.archetype_tags_json or "[]") or ["Untagged"]
        for tag in tags:
            b_list.append(
                ensure_bucket(
                    archetype_buckets[tag],
                    run.model_label,
                    {"archetype": tag, "model_id": run.model_label},
                )
            )

        for b in b_list:
            t = b["per_item"].setdefault(item.id, dict.fromkeys(_TALLIES, 0))
            t["total"] += 1
            t["code_pass"] += int(code_ok)
            if move_choice is not None:
                # Illegal plays and missing MOVE: lines count as blunders: the model failed to find a play.
                blundered = move_choice["status"] in ("illegal", "missing") or bool(move_choice.get("blunder"))
                t["mc_total"] += 1
                t["mc_blunder"] += int(blundered)
                b["mc_total"] += 1
                b["mc_blunder"] += int(blundered)
                b["mc_illegal"] += int(move_choice["status"] == "illegal")
                b["mc_missing"] += int(move_choice["status"] == "missing")
                b["mc_best"] += int(move_choice["status"] == "best")
                if move_choice.get("equity_loss") is not None:
                    b["mc_scored"] += 1
                    b["mc_loss_sum"] += float(move_choice["equity_loss"])
            if is_labeled:
                t["labeled"] += 1
                t["human_pass"] += int(human_ok)
                t["blocker_pass_all"] += int(blocker_pass_all)
                t["full_pass_all"] += int(full_pass_all)
            b["total"] += 1
            if code_ok:
                b["code_pass"] += 1
            if is_labeled:
                b["labeled"] += 1
                if human_ok:
                    b["human_pass"] += 1
                if blocker_pass_all:
                    b["blocker_pass_all"] += 1
                if full_pass_all:
                    b["full_pass_all"] += 1
            if rev.rank_order == 1:
                b["wins"] += 1
            b["concepts_hit"] += len(checked)
            b["concepts_total"] += len(checklist)
            b["tps_sum"] += float(resp.tokens_per_sec or 0.0)
            b["latency_sum"] += int(resp.latency_ms or 0)
            b["cost_sum"] += float(resp.cost_usd or 0.0)

        # TPR / TNR Confusion Matrix (Code Eval predicting Human Fail)
        if is_labeled:
            code_cm.add(
                split,
                actual_error=rev.verdict == "fail",
                predicted_error=not code_ok,
                disagreement=lambda kind, rev=rev, run=run, code_ok=code_ok, split=split: {
                    "type": kind,
                    "review_id": rev.id,
                    "model_id": run.model_label,
                    "blind_alias": rev.blind_alias,
                    "human_verdict": rev.verdict,
                    "code_eval_passed": code_ok,
                    "open_coding_note": rev.open_coding_note,
                    "dataset_split": split,
                },
            )

    def finalize_bucket(b: dict) -> dict:
        den_lbl = b["labeled"]
        den_tot = b["total"]
        per_item = b["per_item"].values()

        def ci(key: str, den: str):
            return rate_ci((t[key], t[den]) for t in per_item)

        move_selection = None
        if b["mc_total"]:
            move_selection = {
                "choices": b["mc_total"],
                "scored": b["mc_scored"],
                "best_rate": pct(b["mc_best"], b["mc_total"]),
                # Mean over legal, scored choices; unlisted plays enter with their lower-bound loss.
                "avg_equity_loss": round(b["mc_loss_sum"] / b["mc_scored"], 3) if b["mc_scored"] else None,
                "blunder_rate": pct(b["mc_blunder"], b["mc_total"]),
                "blunder_rate_ci": ci("mc_blunder", "mc_total"),
                "illegal_rate": pct(b["mc_illegal"], b["mc_total"]),
                "missing_rate": pct(b["mc_missing"], b["mc_total"]),
                "blunder_threshold": BLUNDER_THRESHOLD,
            }
        return {
            **{
                k: v
                for k, v in b.items()
                if k not in ("tps_sum", "latency_sum", "cost_sum", "per_item") and not k.startswith("mc_")
            },
            "move_selection": move_selection,
            "items": len(b["per_item"]),
            "samples_per_item": round(den_tot / max(1, len(b["per_item"])), 2),
            # 95% intervals (Wilson; repeated samples of a position count once their correlation is known).
            "ci": {
                "human_pass_rate": ci("human_pass", "labeled"),
                "code_eval_pass_rate": ci("code_pass", "total"),
                "blocker_pass_all_rate": ci("blocker_pass_all", "labeled"),
                "full_pass_all_rate": ci("full_pass_all", "labeled"),
            },
            "human_pass_rate": pct(b["human_pass"], den_lbl),
            "code_eval_pass_rate": pct(b["code_pass"], den_tot),
            "blocker_pass_all_rate": pct(b["blocker_pass_all"], den_lbl),
            "full_pass_all_rate": pct(b["full_pass_all"], den_lbl),
            "concepts_hit_pct": pct(b["concepts_hit"], b["concepts_total"]),
            "win_rate": pct(b["wins"], den_tot),
            "avg_tps": round(b["tps_sum"] / max(1, den_tot), 1),
            "avg_latency_ms": round(b["latency_sum"] / max(1, den_tot)),
            "total_cost_usd": round(b["cost_sum"], 4),
            "cost_per_100_usd": round((b["cost_sum"] / max(1, den_tot)) * 100.0, 3),
        }

    leaderboard = sorted(
        [finalize_bucket(b) for b in model_buckets.values()],
        key=lambda r: (-r["blocker_pass_all_rate"], -r["human_pass_rate"], -r["code_eval_pass_rate"]),
    )

    failure_pareto = sorted(
        [
            {
                "id": m.id,
                "code": m.code,
                "name": m.name,
                "severity": m.severity,
                "count": failure_counts_global[m.id],
                "by_model": {
                    mid: cnt_map.get(m.id, 0)
                    for mid, cnt_map in failure_counts_by_model.items()
                },
            }
            for m in modes
        ],
        key=lambda x: -x["count"],
    )

    archetype_matrix = [
        {
            "archetype": tag,
            "models": [finalize_bucket(b) for b in model_map.values()],
        }
        for tag, model_map in archetype_buckets.items()
    ]

    return {
        "session_id": session.id,
        "session_name": session.name,
        "status": session.status,
        "total_traces": len(session.reviews),
        "labeled_traces": sum(1 for r in session.reviews if r.verdict is not None),
        "non_model_issue_count": non_model_issues,
        "leaderboard": leaderboard,
        "code_check_breakdown": [
            {**v, "pass_rate": pct(v["passed"], v["total"])} for v in code_check_stats.values()
        ],
        "failure_pareto": failure_pareto,
        "representation_ablation": [finalize_bucket(b) for b in rep_buckets.values()],
        "prompt_mode_ablation": [finalize_bucket(b) for b in prompt_mode_buckets.values()],
        "prompt_version_ablation": [finalize_bucket(b) for b in prompt_version_buckets.values()],
        "archetype_matrix": archetype_matrix,
        "evaluator_validation": code_cm.finalize(),
    }


@router.get("/session/{session_id}")
def get_session_analytics(session_id: int, db: Session = Depends(get_db)):
    session = db.query(ReviewSession).filter(ReviewSession.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Review session not found")
    return blind_session_analytics(compute_session_analytics(session, db), session)
