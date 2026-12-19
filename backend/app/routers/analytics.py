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
from ..db.models import FailureMode, ReviewSession

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


def _pct(num: int, den: int) -> float:
    return round((num / den) * 100.0, 1) if den > 0 else 0.0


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
    archetype_buckets: Dict[str, Dict[str, dict]] = defaultdict(dict)
    failure_counts_global: Dict[int, int] = defaultdict(int)
    failure_counts_by_model: Dict[str, Dict[int, int]] = defaultdict(lambda: defaultdict(int))
    code_check_stats: Dict[str, dict] = {}
    non_model_issues = 0

    # TPR / TNR Confusion Matrix by split ('all', 'train', 'dev', 'test')
    # Positive = Error present (Human verdict == 'fail', Code Eval == failed)
    confusion_by_split: Dict[str, dict] = {
        sp: {"tp": 0, "fp": 0, "tn": 0, "fn": 0, "disagreements": []}
        for sp in ("all", "train", "dev", "test")
    }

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
            }
        return container[key]

    for rev in session.reviews:
        resp = rev.response
        run = resp.run
        item = resp.benchmark_item
        split = item.dataset_split if item.dataset_split in ("train", "dev", "test") else "dev"
        checklist = json.loads(item.gold_checklist_json or "[]")
        checked = json.loads(rev.checked_concepts_json or "[]")
        fm_ids: List[int] = json.loads(rev.failure_mode_ids_json or "[]")
        code_eval = json.loads(resp.code_eval_json or "{}")
        code_ok = bool(resp.code_eval_passed)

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
            failure_counts_by_model[run.model_id][fid] += 1

        # Update model / prompt_mode / board_rep / archetype buckets
        m_key = (run.model_provider, run.model_id, run.prompt_mode, run.board_rep)
        b_list = [
            ensure_bucket(
                model_buckets,
                m_key,
                {
                    "provider": run.model_provider,
                    "model_id": run.model_id,
                    "prompt_mode": run.prompt_mode,
                    "board_rep": run.board_rep,
                },
            ),
            ensure_bucket(rep_buckets, run.board_rep, {"board_rep": run.board_rep}),
            ensure_bucket(prompt_mode_buckets, run.prompt_mode, {"prompt_mode": run.prompt_mode}),
        ]
        tags = json.loads(item.archetype_tags_json or "[]") or ["Untagged"]
        for tag in tags:
            b_list.append(
                ensure_bucket(
                    archetype_buckets[tag],
                    run.model_id,
                    {"archetype": tag, "model_id": run.model_id},
                )
            )

        for b in b_list:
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
            human_fail = rev.verdict == "fail"
            code_fail = not code_ok
            for sp in ("all", split):
                cm = confusion_by_split[sp]
                if human_fail and code_fail:
                    cm["tp"] += 1
                elif not human_fail and code_fail:
                    cm["fp"] += 1
                    cm["disagreements"].append({
                        "type": "FP",
                        "review_id": rev.id,
                        "model_id": run.model_id,
                        "blind_alias": rev.blind_alias,
                        "human_verdict": rev.verdict,
                        "code_eval_passed": code_ok,
                        "open_coding_note": rev.open_coding_note,
                        "dataset_split": split,
                    })
                elif not human_fail and not code_fail:
                    cm["tn"] += 1
                elif human_fail and not code_fail:
                    cm["fn"] += 1
                    cm["disagreements"].append({
                        "type": "FN",
                        "review_id": rev.id,
                        "model_id": run.model_id,
                        "blind_alias": rev.blind_alias,
                        "human_verdict": rev.verdict,
                        "code_eval_passed": code_ok,
                        "open_coding_note": rev.open_coding_note,
                        "dataset_split": split,
                    })

    def finalize_bucket(b: dict) -> dict:
        den_lbl = b["labeled"]
        den_tot = b["total"]
        return {
            **{k: v for k, v in b.items() if k not in ("tps_sum", "latency_sum", "cost_sum")},
            "human_pass_rate": _pct(b["human_pass"], den_lbl),
            "code_eval_pass_rate": _pct(b["code_pass"], den_tot),
            "blocker_pass_all_rate": _pct(b["blocker_pass_all"], den_lbl),
            "full_pass_all_rate": _pct(b["full_pass_all"], den_lbl),
            "concepts_hit_pct": _pct(b["concepts_hit"], b["concepts_total"]),
            "win_rate": _pct(b["wins"], den_tot),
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

    tpr_tnr = {}
    for sp, cm in confusion_by_split.items():
        tp, fp, tn, fn = cm["tp"], cm["fp"], cm["tn"], cm["fn"]
        tpr_tnr[sp] = {
            "tp": tp,
            "fp": fp,
            "tn": tn,
            "fn": fn,
            "tpr": _pct(tp, tp + fn) if (tp + fn) > 0 else None,
            "tnr": _pct(tn, tn + fp) if (tn + fp) > 0 else None,
            "disagreements": cm["disagreements"][:20],
        }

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
            {**v, "pass_rate": _pct(v["passed"], v["total"])} for v in code_check_stats.values()
        ],
        "failure_pareto": failure_pareto,
        "representation_ablation": [finalize_bucket(b) for b in rep_buckets.values()],
        "prompt_mode_ablation": [finalize_bucket(b) for b in prompt_mode_buckets.values()],
        "archetype_matrix": archetype_matrix,
        "evaluator_validation": tpr_tnr,
    }


@router.get("/session/{session_id}")
def get_session_analytics(session_id: int, db: Session = Depends(get_db)):
    session = db.query(ReviewSession).filter(ReviewSession.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Review session not found")
    return compute_session_analytics(session, db)
