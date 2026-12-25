# Evaluation Methodology (Hamel Evals FAQ)

NeonJudge implements the practical evaluation loop recommended in [Hamel Husain & Shreya Shankar's AI Evals FAQ](https://hamel.dev/blog/posts/evals-faq/) for backgammon checkerplay explanations.

## 1. Binary Pass/Fail Instead of 1–5 Likert Scales

Rating an explanation `3` vs. `4` on a Likert scale wastes reviewer time, hides uncertainty in middle values, and produces opaque weighted averages. NeonJudge replaces 1–5 rubrics with:

- **Forced binary verdicts:** **`PASS`** (`P`) or **`FAIL`** (`F`) per trace.
- **Binary sub-checks:** Per-position Gold Key Concepts (e.g., `3/4` expected domain concepts covered) and deterministic code-based assertions.
- **Pass-All rates:**
  - **Blocker Pass-All %:** Passes Human Verdict **and** all deterministic Code Evals **and** has zero `Blocker`-severity failure modes.
  - **Full Pass-All %:** Passes Blocker Pass-All **and** has zero `Tolerable` failure modes.

### Sampling Noise: Repeated Samples & 95% Intervals

An Eval Set of 18 positions moves a pass rate by ~5.5 points per verdict, so most leaderboard and ablation gaps sit inside sampling noise. NeonJudge therefore reports every pass rate (Human Pass, Blocker/Full Pass-All, Code Evals) with a **95% confidence interval**, shown in brackets under the estimate.

- **Samples / position** in the Experiment Runner (1, 3, 5 or 10) repeats each position per configuration; each response stores its `sample_index`.
- With one response per position the interval is the **Wilson score interval**, which stays sensible at small n and at 0% / 100%.
- Repeated samples of one position are correlated, so pooling them as independent would overstate precision. The Wilson interval then uses the **effective sample size** n / deff (Kish design effect from the per-position spread): if every repeat agrees, the interval is as wide as counting positions only; the more repeats vary, the closer it narrows towards the pooled interval.
- Treat two configurations as different only when their intervals clearly separate; more positions narrow intervals far more than more samples of the same positions.

## 2. Deterministic Code-Based Evaluators First

Before spending time aligning an LLM-as-a-Judge, objective backgammon rules are checked deterministically in Python (`backend/app/evals/code_checks.py`) at zero cost on every generated response:

| Check ID | What it verifies |
| :--- | :--- |
| `CODE_NON_EMPTY` | Response emits visible answer text (fails when reasoning models exhaust `max_tokens` inside hidden thinking). |
| `CODE_NO_ILLEGAL_MOVE` | Every player move token (`24/21`, `8/5*`, `bar/22`) obeys opponent blocking, bar entry, bear-off rules, and dice distances (ignoring opponent-perspective and hypothetical-roll clauses). |
| `CODE_NO_GHOST_CHECKER` | No move starts from a point with zero player checkers. |
| `CODE_TARGET_MENTIONED` | The explanation explicitly addresses the target checkerplay (token-level check). |
| `CODE_PIP_MATH_OK` | Checks explicit race totals against canonical before/after values. A stated pip investment can describe the distance actually moved in a complete play. |
| `CODE_PIP_DIRECTION_OK` | Catches `PIP_RACE_FLIP` inversions (e.g., claiming you are behind/in a deficit when canonical pips are strictly lower both before and after the move, with opponent-subject and conditional guards). |
| `CODE_BAR_ENTRY_OK` | Opponent rolls entering at least one checker, or two when explicitly claimed. Only points 1–6 can block entry. |
| `CODE_HIT_ROLLS_OK` | Rolls with at least one legal hit, or hits on both blots when explicitly claimed. |
| `CODE_DANCE_ROLLS_OK` | Rolls with no entry when the opponent has checkers on the bar. |

The reply checks in `backend/app/evals/reply_rolls.py` inspect explicit counts such as “the opponent dances on 25 of 36 rolls” or “the opponent has 11/36 hitting rolls”. They recognize selected English and German wording. On a five-point board with no blots, 11 rolls allow entry, 25 leave the opponent on the bar, and zero can hit. A checker on the bar behind an outer-board prime can still enter.

For each legal target or alternative, NeonJudge flips the board to the opponent’s perspective and tests full legal replies. The 21 dice pairs count as 36 outcomes. Each double has weight one and each other pair has weight two. A roll counts once per event even if several plays hit. Entry uses the number of open faces. With two checkers on the bar, both enter only when both dice are open.

When matching a roll count to a play, the checks skip comparisons in parentheses and stop at the next count or comparison. A number that can refer to either play fails only if it contradicts every applicable count. The checks skip uncertain wording such as hypothetical rolls and odds for a specific blot. The details distinguish verified counts from cases with no recognized claim. A pass means no detected contradiction. Historical traces retain their stored checks. For comparisons, re-evaluate archived text separately with the same check version and inspect the original input facts before attributing an error to a model.

Failed code checks automatically float likely-failing traces to the top of the review queue (**Sort: Code-Eval Failed First**).

### Blind Move Selection (Find the Move)

Every other prompt hands the model the engine's best play ("Explain why X is best"), so it measures explanation quality only. The **Find the move (blind)** task in the Experiment Runner (`framing_mode: choose_move`) asks the model to choose the play itself, starting its answer with `MOVE: <notation>`:

- **No answer leaks:** the prompt shows the position only — no target, contrast or candidate list, no engine data (`position_only` is enforced) and no board format that draws the play (`before_after_diff` is excluded; `vision_png` renders without arrows).
- **Scored deterministically at zero cost:** the chosen play is matched to the stored XG/GNUbg candidates by its resulting board, so any notation of the same play counts. Equity loss = difference to the best play; a legal play outside the analysed list scores at least the worst listed loss; an illegal play or a missing `MOVE:` line is a failure.
- **Analytics:** per configuration, Best Play %, average equity loss (legal choices), blunder rate (loss ≥ 0.080, illegal or missing; with 95% interval) and illegal / missing rates. Choose-move runs form their own leaderboard rows, apart from explain-the-target runs.
- The explanation is still graded as usual; its code checks and hover chips use the model's own play.

## 3. Open Coding → Axial Coding

1. **Open Coding (Trace Journaling):** Review at least **30+ blinded traces** first without locking a rigid rubric. Record the **first/primary failure** observed in the Open Coding journal, highlight exact offending text spans, and check **Non-model / prompt issue** when the problem comes from missing context or board formatting.
2. **Axial Coding (Emergent Failure Taxonomy):** Open the **Axial Coding Studio** to review open-coding journals, run **Suggest Clusters from Notes**, and accept/edit/merge emergent `FailureMode` definitions (`blocker` vs. `tolerable`) until new traces reach theoretical saturation.

## 4. Evaluator Validation (TPR / TNR) & Dataset Splits

Every curated position in an Eval Set is assigned to a `train`, `dev`, or `test` split. NeonJudge computes exact alignment between automated evaluators and human labels (where **Positive = Error / Fail**):

- **TPR (True Positive Rate / Failure Recall):** `TP / (TP + FN)` — fraction of human-identified failures caught by the evaluator.
- **TNR (True Negative Rate / Pass Specificity):** `TN / (TN + FP)` — fraction of good outputs passed without false alarms.
- **Disagreement Inspector:** Lists every **False Negative** (candidate for a targeted LLM-as-a-Judge) and **False Positive** (code-check rule to refine).

## 5. Binary LLM-as-Judge (Train-Only Few-Shot Calibration)

For semantic or coaching failure modes that deterministic code checks cannot detect (such as perspective confusion, fabricated primes, or score blindness), NeonJudge provides a **Binary LLM-as-Judge Lab** (`backend/app/evals/llm_judge.py`):

- **Strictly binary JSON verdicts (`PASS` / `FAIL`)** targeting either a specific emergent `FailureMode` or overall coaching quality — never 1–5 Likert scores.
- **Anti-leakage calibration:** Few-shot examples are drawn exclusively from human-labeled `train` traces so `dev` and `test` TPR/TNR measurements remain unbiased. The example reviews themselves are left out of the judged set, so `train` and `all` exclude them too.
- **Canonical board grounding:** The judge sees the starting position, race and match stakes. For each verifiable, nonterminal target and contrast play, the prompt shows the resulting checker distribution, race margin, blots, legal hitting rolls and, when applicable, open entry faces, entries and dances. Hitting rolls cover every exposed checker together. A claim about a specific blot needs separate evidence. For overall quality, the judge distinguishes the probability of a legal hit from its strategic cost and checks whether a factual error undermines the central explanation. Targeted failure-mode grading keeps the same computed facts and uses its own rubric.
- **Regrading archives:** Given a board, roll and target, the judge prompt flags contradictions using the current scoring logic, including the model’s own choice for blind move selection. The judge must verify each flag in context. This leaves historical code results and previous verdicts intact. Compare models under the same prompt and check revision.
- **Combined validation & exports:** Tracks both standalone **Judge TPR/TNR** and **Combined (Code + Judge) TPR/TNR**, plus FP/FN disagreements, persisted in SQLite and included in Narrative Markdown, JSON, and CSV exports.
