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

import asyncio
import json
import re
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from string import Template

from sqlalchemy.orm import Session

from ..config import settings
from ..db.models import (
    FailureMode,
    LLMJudgeRun,
    LLMJudgeVerdict,
    ResponseReview,
    ReviewSession,
)
from ..db.queries import session_with_traces
from ..db.schemas import LLMJudgeRunRequest
from ..db.serializers import utc_iso
from ..engine.board import BoardState
from ..prompts.representations import format_point_list
from ..prompts.templates import CHOOSE_MOVE, format_match_label
from ..runners.base import LLMCallResult
from ..runners.orchestrator import call_with_retry
from ..runners.registry import call_provider
from .failure_modes import canonical_code
from .metrics import ConfusionMatrices, normalize_split
from .reply_rolls import legal_reply_boards, reply_counts
from .scoring import score_response

_JUDGE_PROMPT_DIR = Path(__file__).resolve().parent.parent / "prompts" / "judge"


@cache
def _judge_template(name: str) -> Template:
    return Template((_JUDGE_PROMPT_DIR / f"{name}.md").read_text(encoding="utf-8").rstrip("\n"))


def build_default_judge_prompt(failure_mode: FailureMode | None = None) -> str:
    """Strictly binary PASS/FAIL judge rubric, from app/prompts/judge/*.md."""
    if failure_mode is None:
        return _judge_template("overall").template
    return _judge_template("failure_mode").safe_substitute(
        code=failure_mode.code,
        name=failure_mode.name,
        definition=failure_mode.definition,
        severity=failure_mode.severity,
    )


def _human_error_label(rev: ResponseReview, failure_mode_id: int | None) -> bool | None:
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
    failure_mode_id: int | None,
    max_examples: int | None = None,
) -> list[dict]:
    """
    Select balanced PASS/FAIL few-shot calibration examples STRICTLY from the `train` split.
    Never pulls examples from `dev` or `test` splits to prevent evaluation leakage.
    """
    if max_examples is None:
        max_examples = settings.judge.few_shot_count
    if max_examples <= 0:
        return []

    train_fails: list[dict] = []
    train_passes: list[dict] = []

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
            "target_move": item.resolved_target,
            "match_context": format_match_label(pos.match_length, pos.away_player, pos.away_opp, pos.crawford),
            "dice": pos.dice,
            "response_excerpt": (rev.response.response_text or "(Empty response)")[: settings.judge.excerpt_chars],
            "human_verdict": "FAIL" if label else "PASS",
            "human_note": rev.open_coding_note.strip() or ("Error present." if label else "Sound explanation."),
        }
        if label:
            train_fails.append(example)
        else:
            train_passes.append(example)

    # Interleave FAIL and PASS examples evenly up to max_examples
    selected: list[dict] = []
    fi = pi = 0
    while len(selected) < max_examples and (fi < len(train_fails) or pi < len(train_passes)):
        if fi < len(train_fails) and len(selected) < max_examples:
            selected.append(train_fails[fi])
            fi += 1
        if pi < len(train_passes) and len(selected) < max_examples:
            selected.append(train_passes[pi])
            pi += 1
    return selected


def format_cube_stakes(
    match_length: int,
    away_player: int,
    away_opp: int,
    cube_value: int,
    cube_owner: int = 0,
    crawford: bool = False,
    board: BoardState | None = None,
) -> str:
    """Authoritative deterministic cube and match-stakes summary for the LLM judge."""
    cube = max(1, int(cube_value or 1))
    owner_txt = "centered" if cube_owner == 0 else ("player" if cube_owner > 0 else "opponent")
    single = cube
    gammon = 2 * cube
    bg = 3 * cube

    gammon_notes: list[str] = []
    if board is not None:
        if board.opp_off > 0:
            gammon_notes.append(f"player gammon IMPOSSIBLE (opp already bore off {board.opp_off})")
        if board.you_off > 0:
            gammon_notes.append(f"opponent gammon IMPOSSIBLE (player already bore off {board.you_off})")

    if not match_length or away_player <= 0 or away_opp <= 0:
        base = f"Cube {cube} (owner: {owner_txt}) | Money game: Single={single} pts, Gammon={gammon} pts, Backgammon={bg} pts"
        if gammon_notes:
            base += " | " + "; ".join(gammon_notes)
        return base

    def _side_stakes(away: int, label: str) -> str:
        if single >= away:
            extra = "gammons irrelevant" if label == "Player" else "losing a gammon costs zero extra"
            return f"{label} ({away}-away): single ({single} pts >= {away}-away) WINS match ({extra})"
        if gammon >= away:
            return (
                f"{label} ({away}-away): single ({single} pts < {away}-away) does NOT win match "
                f"(leaves {away - single}-away); gammon ({gammon} pts >= {away}-away) WINS match"
            )
        return (
            f"{label} ({away}-away): single leaves {away - single}-away; "
            f"gammon leaves {away - gammon}-away"
        )

    dead_txt = ", dead cube" if (crawford or (single >= away_player and single >= away_opp)) else ""
    parts = [
        f"Cube {cube} (owner: {owner_txt}{dead_txt})",
        f"Single={single} pts, Gammon={gammon} pts, Backgammon={bg} pts",
        _side_stakes(away_player, "Player"),
        _side_stakes(away_opp, "Opponent"),
    ]
    if gammon_notes:
        parts.append("; ".join(gammon_notes))
    return " | ".join(parts)


def _race(board: BoardState) -> str:
    if board.pip_diff == 0:
        return "race tied"
    direction = "lead" if board.pip_diff < 0 else "trail"
    return f"you {direction} by {abs(board.pip_diff)} pips"


def format_reply_facts(
    board: BoardState, dice: tuple[int, int], target: str, contrast: str | None, *, overall: bool = True,
) -> str:
    """Ground both plays in the same legal replies used by the numeric checks."""
    lines = []
    for move, points in legal_reply_boards(board, dice, target, contrast):
        after = BoardState(list(points))
        counts = reply_counts(points)
        blots = [i for i in range(1, 25) if points[i] == 1]
        role = "target" if move == target else "contrast"
        lines.append(f"After {role} {move} ({_race(after)}, your blots {blots})")
        lines.append(format_point_list(after))
        events = []
        if counts.entry is not None:
            faces = [i for i in range(1, 7) if points[i] < 2]
            events.extend([f"open entry faces {faces}", f"enter {counts.entry}/36", f"dance {counts.dance}/36"])
            if counts.both is not None:
                events.append(f"enter at least two {counts.both}/36")
        events.extend([f"hit any blot {counts.hit}/36", f"hit at least two {counts.double_hit}/36"])
        lines.append("- Opponent next roll: " + ", ".join(events))
    if not lines:
        return ""
    guidance = (
        "Authoritative legal replies (36 ordered rolls, counted once per event). "
        "Entry means at least one enters. Dance means none enters. "
        "Hits cover all your blots together, including indirect hits. "
        "Do not apply these totals to a single blot or add overlapping events. "
        "Use the supplied race margins and counts for the corresponding move. "
        "Do not invent missing counts."
    )
    if overall:
        guidance += " " + _judge_template("grounding").template
    return "\n".join([guidance, *lines])


def build_judge_user_prompt(
    rev: ResponseReview,
    few_shot_examples: list[dict],
    *,
    overall: bool = True,
) -> str:
    """Build the per-trace user prompt for the LLM judge including train-only few-shot examples."""
    resp = rev.response
    item = resp.benchmark_item
    pos = item.position
    board_dict = json.loads(pos.board_json)
    checklist = json.loads(item.gold_checklist_json or "[]")
    target = item.resolved_target
    match_ctx = format_match_label(pos.match_length, pos.away_player, pos.away_opp, pos.crawford)
    board = BoardState(points=board_dict["points"]) if "points" in board_dict else None
    cube_stakes = format_cube_stakes(
        match_length=pos.match_length,
        away_player=pos.away_player,
        away_opp=pos.away_opp,
        cube_value=pos.cube_value,
        cube_owner=pos.cube_owner,
        crawford=pos.crawford,
        board=board,
    )

    sections: list[str] = []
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
    sections.append(f"- Match Context: {match_ctx}")
    sections.append(f"- Cube & Match Stakes (authoritative): {cube_stakes}")
    sections.append(f"- Dice Roll: {pos.dice} | Target Best Move: {target} | Contrast Move: {item.resolved_contrast or 'N/A'}")
    if board is not None:
        sections.append(
            "- Canonical Board State (player-on-roll moves 24 -> 1, home board 1-6, bar 25; "
            "opponent moves 1 -> 24, opponent home board 19-24, bar 0):"
        )
        sections.append(format_point_list(board))
    else:
        sections.append(
            f"- Canonical Board Pips: You {board_dict.get('you_pips')} pips (Bar: {board_dict.get('you_bar')}) "
            f"vs Opponent {board_dict.get('opp_pips')} pips (Bar: {board_dict.get('opp_bar')})"
        )
    sections.append(f"- Archetype Tags: {', '.join(json.loads(item.archetype_tags_json or '[]')) or 'None'}")
    if checklist:
        sections.append("- Gold Key Concepts: " + " | ".join(c.get("text", "") for c in checklist))
    dice = pos.dice_pair
    if board is not None and dice and all(1 <= die <= 6 for die in dice) and target:
        sections.append(f"- Before the roll: {_race(board)}")
        facts = format_reply_facts(board, dice, target, item.resolved_contrast, overall=overall)
        if facts:
            sections.append(facts)
        # Re-evaluation must not echo archived false alarms or change the trace.
        checks = score_response(
            board=board,
            dice=dice,
            candidates=json.loads(pos.candidates_json or "[]"),
            target_move=target,
            contrast_move=item.resolved_contrast,
            framing=CHOOSE_MOVE if resp.move_choice_json else item.framing_mode,
            text=resp.response_text,
        ).code_eval
        warnings = [f"{c['id']}: {c['details']}" for c in checks["checks"] if not c["passed"]]
        if warnings:
            sections.append("- Automated flags (verify in context before grading): " + "; ".join(warnings))
    sections.append("")
    sections.append("### Candidate LLM Explanation:")
    sections.append(resp.response_text.strip() or "(Empty response)")
    sections.append("")
    sections.append('Return ONLY valid JSON: {"verdict": "PASS" or "FAIL", "reasoning": "..."}')
    return "\n".join(sections)


def parse_judge_json(raw_text: str) -> tuple[str | None, str]:
    """Parse strictly binary PASS/FAIL verdict and reasoning from judge LLM output."""
    text = (raw_text or "").strip()
    if not text:
        return None, "Judge returned empty output."

    candidates: list[str] = [text]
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


def _run_mock_judge(rev: ResponseReview, failure_mode: FailureMode | None) -> LLMCallResult:
    """Deterministic, zero-cost mock judge for CI tests and offline workflow demos."""
    resp = rev.response
    text = (resp.response_text or "").strip()
    lower = text.lower()
    item = resp.benchmark_item
    tags = [t.lower() for t in json.loads(item.archetype_tags_json or "[]")]

    if not text:
        payload = {"verdict": "FAIL", "reasoning": "Empty response with no visible coaching explanation."}
        return LLMCallResult(response_text=json.dumps(payload), latency_ms=5, tokens_per_sec=200.0, cost_usd=0.0)

    reasons: list[str] = []
    code = canonical_code(failure_mode.code) if failure_mode else "OVERALL"

    if code in ("OVERALL", "PERSPECTIVE_CONFUSION", "BOARD_HALLUC"):
        if "7-point prime" in lower or "landing point in his home board" in lower or "zero blots" in lower:
            reasons.append("Hallucinated board structure or confused perspective.")
    if code in ("OVERALL", "SCORE_BLIND"):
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
    failure_mode: FailureMode | None,
) -> LLMCallResult:
    prov = req.judge_provider.lower()
    if prov == "mock":
        return _run_mock_judge(rev, failure_mode)
    return await call_provider(
        provider=req.judge_provider,
        model_id=req.judge_model_id,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        temperature=req.temperature,
        max_tokens=req.max_tokens,
        enable_thinking=req.enable_thinking,
        effort=req.effort,
    )


async def execute_llm_judge_run(db: Session, req: LLMJudgeRunRequest) -> LLMJudgeRun:
    session = session_with_traces(db, req.session_id)
    if not session:
        raise ValueError(f"Review session {req.session_id} not found")

    failure_mode: FailureMode | None = None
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

    # Nothing is written until every judge call has returned: an open write transaction would hold
    # SQLite's write lock for minutes and make reviewers' saves and experiment runs fail (GitHub #39).
    started_at = datetime.now(UTC)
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
        created_at=started_at,
    )

    # The judge sees each few-shot review together with its human verdict: judging those again would
    # score answers it was shown and inflate the `all`/`train` TPR/TNR (GitHub #41).
    shown_review_ids = {ex["review_id"] for ex in few_shot}
    targets = []
    for rev in session.reviews:
        if rev.id in shown_review_ids:
            continue
        split = normalize_split(rev.response.benchmark_item.dataset_split)
        if split not in allowed_splits:
            continue
        if req.labeled_only and rev.verdict is None:
            continue
        targets.append((rev, build_judge_user_prompt(rev, few_shot, overall=failure_mode is None)))

    # Calls run side by side under the provider's concurrency limit, with the experiment runner's retries.
    results = await asyncio.gather(
        *(
            call_with_retry(
                req.judge_provider,
                lambda rev=rev, user_prompt=user_prompt: _invoke_judge_model(
                    req, system_prompt, user_prompt, rev, failure_mode
                ),
            )
            for rev, user_prompt in targets
        )
    )

    had_error = False
    verdicts: list[LLMJudgeVerdict] = []
    for (rev, _), call_res in zip(targets, results, strict=True):
        err_msg = call_res.error_message
        verdict: str | None = None
        reasoning = ""
        if err_msg:
            had_error = True
        else:
            verdict, reasoning = parse_judge_json(call_res.response_text)
            if verdict is None:
                had_error = True
                err_msg = reasoning

        verdicts.append(
            LLMJudgeVerdict(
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
    judge_run.verdicts = verdicts
    db.add(judge_run)
    db.commit()
    db.refresh(judge_run)
    return judge_run


def compute_judge_validation(judge_run: LLMJudgeRun, failure_mode: FailureMode | None = None) -> dict:
    """
    Compute confusion matrices, TPR (failure recall), TNR (pass specificity), and FP/FN
    disagreements across `all`, `train`, `dev`, and `test` splits for:
      1. `judge_validation`: standalone LLM judge vs human ground truth
      2. `combined_validation`: deterministic code checks + LLM judge (overall fail) vs human verdict
    """
    judge_cm = ConfusionMatrices()
    combined_cm = ConfusionMatrices()
    verdict_rows: list[dict] = []

    for jv in judge_run.verdicts:
        rev = jv.review
        resp = jv.response
        run = resp.run
        item = resp.benchmark_item
        split = normalize_split(item.dataset_split)

        human_err = _human_error_label(rev, judge_run.failure_mode_id)
        judge_err = (jv.verdict == "fail") if jv.verdict in ("pass", "fail") else None

        verdict_rows.append({
            "id": jv.id,
            "review_id": jv.review_id,
            "response_id": jv.response_id,
            "dataset_split": split,
            "model_id": run.model_label,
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
            judge_cm.add(
                split,
                actual_error=human_err,
                predicted_error=judge_err,
                disagreement=lambda kind, rev=rev, run=run, jv=jv, split=split, human_err=human_err: {
                    "type": kind,
                    "review_id": rev.id,
                    "model_id": run.model_label,
                    "dataset_split": split,
                    "human_verdict": "fail" if human_err else "pass",
                    "judge_verdict": jv.verdict,
                    "judge_reasoning": jv.reasoning,
                    "open_coding_note": rev.open_coding_note,
                },
            )

        # Combined (Code Evals + LLM Judge) evaluated against overall human verdict
        if rev.verdict is not None and judge_err is not None:
            combined_cm.add(
                split,
                actual_error=rev.verdict == "fail",
                predicted_error=(not bool(resp.code_eval_passed)) or judge_err,
            )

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
        "created_at": utc_iso(judge_run.created_at),
        "total_judged": len(judge_run.verdicts),
        "error_count": sum(1 for v in judge_run.verdicts if v.error_message),
        "total_cost_usd": round(sum(float(v.cost_usd or 0.0) for v in judge_run.verdicts), 4),
        "validation": judge_cm.finalize(),
        "combined_validation": combined_cm.finalize(),
        "verdicts": verdict_rows,
    }


def summarize_session_judge_runs(db: Session, session: ReviewSession) -> list[dict]:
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
