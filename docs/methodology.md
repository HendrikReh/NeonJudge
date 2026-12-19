# Evaluation Methodology (Hamel Evals FAQ)

NeonJudge implements the practical evaluation loop recommended in [Hamel Husain & Shreya Shankar's AI Evals FAQ](https://hamel.dev/blog/posts/evals-faq/) for backgammon checkerplay explanations.

## 1. Binary Pass/Fail Instead of 1–5 Likert Scales

Rating an explanation `3` vs. `4` on a Likert scale wastes reviewer time, hides uncertainty in middle values, and produces opaque weighted averages. NeonJudge replaces 1–5 rubrics with:

- **Forced binary verdicts:** **`PASS`** (`P`) or **`FAIL`** (`F`) per trace.
- **Binary sub-checks:** Per-position Gold Key Concepts (e.g., `3/4` expected domain concepts covered) and deterministic code-based assertions.
- **Pass-All rates:**
  - **Blocker Pass-All %:** Passes Human Verdict **and** all deterministic Code Evals **and** has zero `Blocker`-severity failure modes.
  - **Full Pass-All %:** Passes Blocker Pass-All **and** has zero `Tolerable` failure modes.

## 2. Deterministic Code-Based Evaluators First

Before spending time aligning an LLM-as-a-Judge, objective backgammon rules are checked deterministically in Python (`backend/app/evals/code_checks.py`) at zero cost on every generated response:

| Check ID | What it verifies |
| :--- | :--- |
| `CODE_NO_ILLEGAL_MOVE` | Every move token (`24/21`, `8/5*`, `bar/22`) obeys opponent blocking, bar entry, bear-off rules, and dice distances. |
| `CODE_NO_GHOST_CHECKER` | No move starts from a point with zero player checkers. |
| `CODE_TARGET_MENTIONED` | The explanation explicitly addresses the target checkerplay. |
| `CODE_PIP_MATH_OK` | Any explicit `NNN pips` claim matches canonical before/after pip counts. |

Failed code checks automatically float likely-failing traces to the top of the review queue (**Sort: Code-Eval Failed First**).

## 3. Open Coding → Axial Coding

1. **Open Coding (Trace Journaling):** Review at least **30+ blinded traces** first without locking a rigid rubric. Record the **first/primary failure** observed in the Open Coding journal, highlight exact offending text spans, and check **Non-model / prompt issue** when the problem comes from missing context or board formatting.
2. **Axial Coding (Emergent Failure Taxonomy):** Open the **Axial Coding Studio** to review open-coding journals, run **Suggest Clusters from Notes**, and accept/edit/merge emergent `FailureMode` definitions (`blocker` vs. `tolerable`) until new traces reach theoretical saturation.

## 4. Evaluator Validation (TPR / TNR) & Dataset Splits

Every curated position in an Eval Set is assigned to a `train`, `dev`, or `test` split. NeonJudge computes exact alignment between automated evaluators and human labels (where **Positive = Error / Fail**):

- **TPR (True Positive Rate / Failure Recall):** `TP / (TP + FN)` — fraction of human-identified failures caught by the evaluator.
- **TNR (True Negative Rate / Pass Specificity):** `TN / (TN + FP)` — fraction of good outputs passed without false alarms.
- **Disagreement Inspector:** Lists every **False Negative** (candidate for a targeted LLM-as-a-Judge) and **False Positive** (code-check rule to refine).
