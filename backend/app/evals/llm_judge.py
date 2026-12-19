"""
Binary LLM-as-Judge Evaluator & TPR/TNR Validation (Hamel Husain & Shreya Shankar Evals FAQ).

Key invariants:
- Strictly binary PASS / FAIL verdicts (never 1-5 Likert scores).
- Targets either a specific emergent FailureMode from Axial Coding or overall coaching quality.
- Few-shot calibration examples are drawn STRICTLY from `dataset_split == "train"` human-labeled
  traces so `dev` and `test` splits remain leak-free for honest TPR / TNR validation.
- Positive class = Error / Fail (matching `analytics.py`):
  - TPR (Failure Recall) = TP / (TP + FN)
  - TNR (Pass Specificity) = TN / (TN + FP)
"""

from __future__ import annotations

import json
import re
from typing import Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from ..config import settings
from ..db.models import (
    FailureMode,
    LLMJudgeRun,
    LLMJudgeVerdict,
    ResponseReview,
    ReviewSession,
)
from ..db.schemas import LLMJudgeRunRequest
from ..engine.board import BoardState
from ..prompts.representations import _format_point_list
from ..runners.base import LLMCallResult
from ..runners.hyperscalers import call_anthropic, call_gemini
from ..runners.omlx import call_openai_compatible


def _pct(num: int, den: int) -> float:
    return round((num / den) * 100.0, 1) if den > 0 else 0.0


def build_default_judge_prompt(failure_mode: Optional[FailureMode] = None) -> str:
    """Build a concise, strictly binary PASS/FAIL judge rubric prompt."""
    if failure_mode is not None:
        return (
            f"You are a strict backgammon evaluation judge checking for ONE specific failure mode:\n"
            f"- Failure Mode Code: {failure_mode.code}\n"
            f"- Name: {failure_mode.name}\n"
            f"- Definition: {failure_mode.definition}\n"
            f"- Severity: {failure_mode.severity}\n\n"
            "Return FAIL if this failure mode is present in the candidate explanation, or PASS if it is NOT present.\n"
            "Do NOT use numeric scales. Respond ONLY with a JSON object:\n"
            '{"verdict": "PASS" or "FAIL", "reasoning": "<1-2 concise sentences citing concrete evidence>"}'
        )

    return (
        "You are a strict backgammon evaluation judge grading a candidate checkerplay explanation.\n"
        "Return FAIL if the explanation contains any serious error: illegal/blocked move advice, "
        "hallucinated board state or perspective confusion (e.g. calling your own home point an anchor "
        "or inventing impossible primes), wrong pip-race lead/deficit, ignoring decisive match-score "
        "factors (DMP / Crawford / Gammon-Go / Gammon-Save), or empty/unhelpful output.\n"
        "Return PASS only if the explanation is legally sound, faithful to the board and score, and "
        "clearly explains why the target move is best.\n"
        "Do NOT use numeric scales. Respond ONLY with a JSON object:\n"
        '{"verdict": "PASS" or "FAIL", "reasoning": "<1-2 concise sentences citing concrete evidence>"}'
    )


def _human_error_label(rev: ResponseReview, failure_mode_id: Optional[int]) -> Optional[bool]:
    """
    Ground-truth binary human error label for confusion-matrix validation:
    - True  = Error present (Positive / FAIL)
    - False = No error (Negative / PASS)
    - None  = Unlabeled by human
    """
    if rev.verdict is None:
        return None
    if failure_mode_id is None:
        return rev.verdict == "fail"
    fm_ids = [int(x) for x in json.loads(rev.failure_mode_ids_json or "[]")]
    return failure_mode_id in fm_ids


def select_train_few_shot_examples(
    session: ReviewSession,
    failure_mode_id: Optional[int],
    max_examples: int = 4,
) -> List[dict]:
    """
    Select balanced PASS/FAIL few-shot calibration examples STRICTLY from the `train` split.
    Never pulls examples from `dev` or `test` splits to prevent evaluation leakage.
    """
    if max_examples <= 0:
        return []

    train_fails: List[dict] = []
    train_passes: List[dict] = []

    for rev in session.reviews:
        item = rev.response.benchmark_item
        if item.dataset_split != "train":
            continue
        label = _human_error_label(rev, failure_mode_id)
        if label is None:
            continue
        pos = item.position
        example = {
            "review_id": rev.id,
            "target_move": item.target_move or pos.best_move or pos.recorded_move,
            "match_context": (
                f"{pos.match_length}-pt match ({pos.away_player}a-{pos.away_opp}a"
                f"{', Crawford' if pos.crawford else ''})"
                if pos.match_length > 0
                else "Money game"
            ),
            "dice": pos.dice,
            "response_excerpt": (rev.response.response_text or "(Empty response)")[:500],
            "human_verdict": "FAIL" if label else "PASS",
            "human_note": rev.open_coding_note.strip() or ("Error present." if label else "Sound explanation."),
        }
        if label:
            train_fails.append(example)
        else:
            train_passes.append(example)

    # Interleave FAIL and PASS examples evenly up to max_examples
    selected: List[dict] = []
    fi = pi = 0
    while len(selected) < max_examples and (fi < len(train_fails) or pi < len(train_passes)):
        if fi < len(train_fails) and len(selected) < max_examples:
            selected.append(train_fails[fi])
            fi += 1
        if pi < len(train_passes) and len(selected) < max_examples:
            selected.append(train_passes[pi])
            pi += 1
    return selected


def build_judge_user_prompt(
    rev: ResponseReview,
    few_shot_examples: List[dict],
) -> str:
    """Build the per-trace user prompt for the LLM judge including train-only few-shot examples."""
    resp = rev.response
    item = resp.benchmark_item
    pos = item.position
    board_dict = json.loads(pos.board_json)
    code_eval = json.loads(resp.code_eval_json or "{}")
    failed_checks = [
        f"{c['id']}: {c['details']}"
        for c in code_eval.get("checks", [])
        if not c.get("passed")
    ]
    checklist = json.loads(item.gold_checklist_json or "[]")
    target = item.target_move or pos.best_move or pos.recorded_move
    match_ctx = (
        f"{pos.match_length}-pt match, {pos.away_player}-away / {pos.away_opp}-away"
        f"{' (Crawford)' if pos.crawford else ''}"
        if pos.match_length > 0
        else "Money game"
    )

    sections: List[str] = []
    if few_shot_examples:
        sections.append("## Human Calibration Examples (from train split only)")
        for idx, ex in enumerate(few_shot_examples, start=1):
            expected_json = json.dumps(
                {"verdict": ex["human_verdict"], "reasoning": ex["human_note"]}
            )
            sections.append(
                f"Example {idx} ({ex['match_context']}, roll {ex['dice']}, target {ex['target_move']}):\n"
                f"Candidate excerpt: {ex['response_excerpt']}\n"
                f"Expected JSON: {expected_json}"
            )
        sections.append("")

    sections.append("## Trace to Evaluate")
    sections.append(f"- Match Context: {match_ctx} | Cube: {pos.cube_value}")
    sections.append(f"- Dice Roll: {pos.dice} | Target Best Move: {target} | Contrast Move: {item.contrast_move or 'N/A'}")
    board = BoardState(points=board_dict["points"]) if "points" in board_dict else None
    if board is not None:
        sections.append("- Canonical Board State (player-on-roll moves 24 -> 1; opponent moves 1 -> 24):")
        sections.append(_format_point_list(board))
    else:
        sections.append(
            f"- Canonical Board Pips: You {board_dict.get('you_pips')} pips (Bar: {board_dict.get('you_bar')}) "
            f"vs Opponent {board_dict.get('opp_pips')} pips (Bar: {board_dict.get('opp_bar')})"
        )
    sections.append(f"- Archetype Tags: {', '.join(json.loads(item.archetype_tags_json or '[]')) or 'None'}")
    if checklist:
        sections.append("- Gold Key Concepts: " + " | ".join(c.get("text", "") for c in checklist))
    sections.append(
        "- Deterministic Code Checks: "
        + ("ALL PASSED" if resp.code_eval_passed else "; ".join(failed_checks) or "FAILED")
    )
    sections.append("")
    sections.append("### Candidate LLM Explanation:")
    sections.append(resp.response_text.strip() or "(Empty response)")
    sections.append("")
    sections.append('Return ONLY valid JSON: {"verdict": "PASS" or "FAIL", "reasoning": "..."}')
    return "\n".join(sections)


def parse_judge_json(raw_text: str) -> Tuple[Optional[str], str]:
    """Parse strictly binary PASS/FAIL verdict and reasoning from judge LLM output."""
    text = (raw_text or "").strip()
    if not text:
        return None, "Judge returned empty output."

    candidates: List[str] = [text]
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        candidates.insert(0, fenced.group(1))
    for match in re.finditer(r"\{[^{}]*\}", text, flags=re.DOTALL):
        candidates.append(match.group(0))
    brace = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if brace:
        candidates.append(brace.group(0))

    for candidate_json in candidates:
        try:
            obj = json.loads(candidate_json)
            if not isinstance(obj, dict):
                continue
            v = str(obj.get("verdict", "")).strip().lower()
            r = str(obj.get("reasoning", "")).strip()
            if v in ("pass", "fail"):
                return v, r or f"Judge returned {v.upper()}."
        except Exception:
            continue

    # Fallback pattern matching for explicit PASS / FAIL token
    m = re.search(r'(?i)"?verdict"?\s*[:=]\s*"?(pass|fail)"?', text)
    if m:
        return m.group(1).lower(), text[:280]
    m2 = re.search(r"(?i)\b(PASS|FAIL)\b", text)
    if m2:
        return m2.group(1).lower(), text[:280]
    return None, f"Unparseable judge output: {text[:200]}"


def _run_mock_judge(rev: ResponseReview, failure_mode: Optional[FailureMode]) -> LLMCallResult:
    """Deterministic, zero-cost mock judge for CI tests and offline workflow demos."""
    resp = rev.response
    text = (resp.response_text or "").strip()
    lower = text.lower()
    item = resp.benchmark_item
    tags = [t.lower() for t in json.loads(item.archetype_tags_json or "[]")]

    if not text:
        payload = {"verdict": "FAIL", "reasoning": "Empty response with no visible coaching explanation."}
        return LLMCallResult(response_text=json.dumps(payload), latency_ms=5, tokens_per_sec=200.0, cost_usd=0.0)

    reasons: List[str] = []
    code = (failure_mode.code.upper() if failure_mode else "OVERALL")

    if code in ("OVERALL", "PERSPECTIVE_CONFUSION", "BOARD_HALLUC", "BLOT_HALLUC"):
        if "7-point prime" in lower or "landing point in his home board" in lower or "zero blots" in lower:
            reasons.append("Hallucinated board structure or confused perspective.")
    if code in ("OVERALL", "SCORE_BLIND", "SCORE_OMIT"):
        if ("dmp" in tags and "won gammon" in lower) or (
            any(t in tags for t in ("gammon-go", "gammon-save", "dmp", "crawford", "match-score critical"))
            and not any(k in lower for k in ("dmp", "gammon", "crawford", "away", "score", "match"))
        ):
            reasons.append("Failed to account accurately for critical match-score context.")
    if code in ("OVERALL", "ILLEGAL_MOVE", "PIP_RACE_FLIP"):
        if not resp.code_eval_passed:
            reasons.append("Failed deterministic backgammon legality or pip-math code checks.")

    verdict = "FAIL" if reasons else "PASS"
    reasoning = " ".join(reasons) if reasons else "Explanation satisfies binary rubric criteria with no detected errors."
    return LLMCallResult(
        response_text=json.dumps({"verdict": verdict, "reasoning": reasoning}),
        latency_ms=8,
        tokens_per_sec=180.0,
        cost_usd=0.0,
    )


async def _invoke_judge_model(
    req: LLMJudgeRunRequest,
    system_prompt: str,
    user_prompt: str,
    rev: ResponseReview,
    failure_mode: Optional[FailureMode],
) -> LLMCallResult:
    prov = req.judge_provider.lower()
    if prov == "mock":
        return _run_mock_judge(rev, failure_mode)
    if prov == "omlx":
        return await call_openai_compatible(
            base_url=settings.omlx_base_url,
            api_key=settings.omlx_api_key,
            provider="omlx",
            model_id=req.judge_model_id,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=req.temperature,
            max_tokens=req.max_tokens,
            enable_thinking=req.enable_thinking,
        )
    if prov == "openai":
        return await call_openai_compatible(
            base_url=settings.openai_base_url,
            api_key=settings.openai_api_key,
            provider="openai",
            model_id=req.judge_model_id,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=req.temperature,
            max_tokens=req.max_tokens,
        )
    if prov == "openrouter":
        return await call_openai_compatible(
            base_url="https://openrouter.ai/api/v1",
            api_key=settings.openrouter_api_key,
            provider="openrouter",
            model_id=req.judge_model_id,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=req.temperature,
            max_tokens=req.max_tokens,
        )
    if prov == "anthropic":
        return await call_anthropic(
            api_key=settings.anthropic_api_key,
            model_id=req.judge_model_id,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=req.temperature,
            max_tokens=req.max_tokens,
        )
    if prov == "gemini":
        return await call_gemini(
            api_key=settings.gemini_api_key,
            model_id=req.judge_model_id,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=req.temperature,
            max_tokens=req.max_tokens,
        )
    return LLMCallResult(response_text="", error_message=f"Unsupported judge provider: {req.judge_provider}")


async def execute_llm_judge_run(db: Session, req: LLMJudgeRunRequest) -> LLMJudgeRun:
    session = db.query(ReviewSession).filter(ReviewSession.id == req.session_id).first()
    if not session:
        raise ValueError(f"Review session {req.session_id} not found")

    failure_mode: Optional[FailureMode] = None
    if req.failure_mode_id is not None:
        failure_mode = (
            db.query(FailureMode)
            .filter(
                FailureMode.id == req.failure_mode_id,
                FailureMode.benchmark_id == session.benchmark_id,
            )
            .first()
        )
        if not failure_mode:
            raise ValueError(f"Failure mode {req.failure_mode_id} not found for benchmark {session.benchmark_id}")

    system_prompt = (req.prompt_template or "").strip() or build_default_judge_prompt(failure_mode)
    few_shot = select_train_few_shot_examples(session, req.failure_mode_id, max_examples=req.few_shot_count)
    allowed_splits = {s for s in req.target_splits if s in ("train", "dev", "test")} or {"train", "dev", "test"}

    run_name = (req.name or "").strip() or (
        f"Judge: {failure_mode.code} ({req.judge_model_id})"
        if failure_mode
        else f"Judge: Overall Quality ({req.judge_model_id})"
    )

    judge_run = LLMJudgeRun(
        session_id=session.id,
        benchmark_id=session.benchmark_id,
        failure_mode_id=req.failure_mode_id,
        name=run_name,
        judge_provider=req.judge_provider,
        judge_model_id=req.judge_model_id,
        prompt_template=system_prompt,
        few_shot_count=len(few_shot),
        target_splits_json=json.dumps(sorted(allowed_splits)),
        status="running",
    )
    db.add(judge_run)
    db.flush()

    had_error = False
    for rev in session.reviews:
        item = rev.response.benchmark_item
        split = item.dataset_split if item.dataset_split in ("train", "dev", "test") else "dev"
        if split not in allowed_splits:
            continue
        if req.labeled_only and rev.verdict is None:
            continue

        user_prompt = build_judge_user_prompt(rev, few_shot)
        call_res = await _invoke_judge_model(req, system_prompt, user_prompt, rev, failure_mode)
        err_msg = call_res.error_message
        verdict: Optional[str] = None
        reasoning = ""
        if err_msg:
            had_error = True
        else:
            verdict, reasoning = parse_judge_json(call_res.response_text)
            if verdict is None:
                had_error = True
                err_msg = reasoning

        db.add(
            LLMJudgeVerdict(
                judge_run_id=judge_run.id,
                review_id=rev.id,
                response_id=rev.response_id,
                verdict=verdict,
                reasoning=reasoning,
                latency_ms=call_res.latency_ms,
                tokens_per_sec=call_res.tokens_per_sec,
                cost_usd=call_res.cost_usd,
                error_message=err_msg,
            )
        )

    judge_run.status = "completed_with_errors" if had_error else "completed"
    db.commit()
    db.refresh(judge_run)
    return judge_run


def compute_judge_validation(judge_run: LLMJudgeRun, failure_mode: Optional[FailureMode] = None) -> dict:
    """
    Compute confusion matrices, TPR (failure recall), TNR (pass specificity), and FP/FN
    disagreements across `all`, `train`, `dev`, and `test` splits for:
      1. `judge_validation`: standalone LLM judge vs human ground truth
      2. `combined_validation`: deterministic code checks + LLM judge (overall fail) vs human verdict
    """
    def _empty_buckets() -> Dict[str, dict]:
        return {
            sp: {"tp": 0, "fp": 0, "tn": 0, "fn": 0, "disagreements": []}
            for sp in ("all", "train", "dev", "test")
        }

    judge_cm = _empty_buckets()
    combined_cm = _empty_buckets()
    verdict_rows: List[dict] = []

    for jv in judge_run.verdicts:
        rev = jv.review
        resp = jv.response
        run = resp.run
        item = resp.benchmark_item
        split = item.dataset_split if item.dataset_split in ("train", "dev", "test") else "dev"

        human_err = _human_error_label(rev, judge_run.failure_mode_id)
        judge_err = (jv.verdict == "fail") if jv.verdict in ("pass", "fail") else None

        verdict_rows.append({
            "id": jv.id,
            "review_id": jv.review_id,
            "response_id": jv.response_id,
            "dataset_split": split,
            "model_id": run.model_id,
            "prompt_mode": run.prompt_mode,
            "target_move": item.target_move,
            "human_verdict": rev.verdict,
            "human_error": human_err,
            "judge_verdict": jv.verdict,
            "reasoning": jv.reasoning,
            "code_eval_passed": bool(resp.code_eval_passed),
            "latency_ms": jv.latency_ms,
            "cost_usd": jv.cost_usd,
            "error_message": jv.error_message,
        })

        if human_err is not None and judge_err is not None:
            for sp in ("all", split):
                cm = judge_cm[sp]
                if human_err and judge_err:
                    cm["tp"] += 1
                elif not human_err and judge_err:
                    cm["fp"] += 1
                    cm["disagreements"].append({
                        "type": "FP",
                        "review_id": rev.id,
                        "model_id": run.model_id,
                        "dataset_split": split,
                        "human_verdict": "fail" if human_err else "pass",
                        "judge_verdict": jv.verdict,
                        "judge_reasoning": jv.reasoning,
                        "open_coding_note": rev.open_coding_note,
                    })
                elif not human_err and not judge_err:
                    cm["tn"] += 1
                elif human_err and not judge_err:
                    cm["fn"] += 1
                    cm["disagreements"].append({
                        "type": "FN",
                        "review_id": rev.id,
                        "model_id": run.model_id,
                        "dataset_split": split,
                        "human_verdict": "fail" if human_err else "pass",
                        "judge_verdict": jv.verdict,
                        "judge_reasoning": jv.reasoning,
                        "open_coding_note": rev.open_coding_note,
                    })

        # Combined (Code Evals + LLM Judge) evaluated against overall human verdict
        if rev.verdict is not None and judge_err is not None:
            overall_human_fail = rev.verdict == "fail"
            combined_fail = (not bool(resp.code_eval_passed)) or judge_err
            for sp in ("all", split):
                cm = combined_cm[sp]
                if overall_human_fail and combined_fail:
                    cm["tp"] += 1
                elif not overall_human_fail and combined_fail:
                    cm["fp"] += 1
                elif not overall_human_fail and not combined_fail:
                    cm["tn"] += 1
                elif overall_human_fail and not combined_fail:
                    cm["fn"] += 1

    def _finalize(buckets: Dict[str, dict]) -> dict:
        out = {}
        for sp, cm in buckets.items():
            tp, fp, tn, fn = cm["tp"], cm["fp"], cm["tn"], cm["fn"]
            out[sp] = {
                "tp": tp,
                "fp": fp,
                "tn": tn,
                "fn": fn,
                "tpr": _pct(tp, tp + fn) if (tp + fn) > 0 else None,
                "tnr": _pct(tn, tn + fp) if (tn + fp) > 0 else None,
                "disagreements": cm["disagreements"][:20],
            }
        return out

    return {
        "id": judge_run.id,
        "session_id": judge_run.session_id,
        "benchmark_id": judge_run.benchmark_id,
        "failure_mode_id": judge_run.failure_mode_id,
        "failure_mode_code": failure_mode.code if failure_mode else "OVERALL",
        "failure_mode_name": failure_mode.name if failure_mode else "Overall Coaching Quality",
        "name": judge_run.name,
        "judge_provider": judge_run.judge_provider,
        "judge_model_id": judge_run.judge_model_id,
        "prompt_template": judge_run.prompt_template,
        "few_shot_count": judge_run.few_shot_count,
        "target_splits": json.loads(judge_run.target_splits_json or "[]"),
        "status": judge_run.status,
        "created_at": judge_run.created_at.isoformat(),
        "total_judged": len(judge_run.verdicts),
        "error_count": sum(1 for v in judge_run.verdicts if v.error_message),
        "total_cost_usd": round(sum(float(v.cost_usd or 0.0) for v in judge_run.verdicts), 4),
        "validation": _finalize(judge_cm),
        "combined_validation": _finalize(combined_cm),
        "verdicts": verdict_rows,
    }


def summarize_session_judge_runs(db: Session, session: ReviewSession) -> List[dict]:
    """Validation summaries (TPR/TNR, confusion matrices, verdicts) for every judge run in a session, newest first."""
    modes = {
        m.id: m
        for m in db.query(FailureMode).filter(FailureMode.benchmark_id == session.benchmark_id).all()
    }
    runs = (
        db.query(LLMJudgeRun)
        .filter(LLMJudgeRun.session_id == session.id)
        .order_by(LLMJudgeRun.created_at.desc())
        .all()
    )
    return [
        compute_judge_validation(jr, modes.get(jr.failure_mode_id) if jr.failure_mode_id else None)
        for jr in runs
    ]
