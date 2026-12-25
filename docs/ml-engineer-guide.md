# Machine Learning Engineer Guide

This guide is for ML and AI evaluation engineers using **NeonJudge** to run controlled model comparisons, prompt/representation ablations, local Apple Silicon quantization benchmarks, and statistically valid evaluator calibration.

## 1. Experiment Matrix & Controlled Variables

NeonJudge isolates evaluation axes cleanly so every leaderboard row represents a distinct configuration `(model_label, prompt_label, prompt_mode, board_rep, framing_mode)`:

| Axis | Values | Research Question Answered |
| :--- | :--- | :--- |
| **Model & Effort** | Local oMLX models; Anthropic Claude (`effort`: `low` / `medium` / `high` / `xhigh` / `max`); OpenAI; Gemini; OpenRouter | Capability vs. latency (`tok/s`) vs. USD cost per 100 traces |
| **Prompt Version** | Immutable templates (`Default v1`, custom `v2`, …) via `prompt_template_ids` | Does prompt wording reduce perspective confusion, pip flips, or verbosity? |
| **Prompt Mode** | `position_only` vs. `engine_grounded` | Raw board-reading & tactical reasoning vs. engine-grounded pedagogical translation |
| **Board Representation** | `structured_points`, `structured_xgid`, `ascii_board`, `before_after_diff`, `vision_png` | Which symbolic or visual encoding minimizes spatial hallucinations? |
| **Task Framing** | `single_best`, `contrast`, or blind `choose_move` | Explanation fidelity vs. true checkerplay move-finding strength (equity loss) |
| **Repeated Samples (`n`)** | `1`, `3`, `5`, `10` per position | Reduces sampling variance and measures run-to-run stability |

![Experiment Matrix Runner showing Prompt Versions picker and live Claude 5.5 vs Qwen4 runs](assets/screenshots/03-experiment-runner.png)

---

## 2. Dataset Split Hygiene & Statistical Rigor

### Strict `train` / `dev` / `test` Discipline

- **`train`:** Use for Open Coding error discovery, prompt iteration, code-check calibration, and **LLM-as-Judge few-shot examples** (enforced in `backend/app/evals/llm_judge.py`: `select_train_few_shot_examples` never reads `dev` or `test`).
- **`dev`:** Use for measuring Prompt Version / Representation ablations and validating Judge **TPR** (failure recall) and **TNR** (pass specificity) during iteration.
- **`test`:** Hold out untouched until final model selection or paper/blog reporting.

Built-in stratified datasets (all 6 `train` / 6 `dev` / 6 `test`):

- **`POST /api/benchmarks/seed-xg-v2`** — 18 authentic 13-pt eXtreme Gammon tournament blunders (`sample_data/stratified_xg_blunders_v2.json`), 1 per archetype per split (`Crawford`, `Bar Entry`, `Bear-off`, `Cubed`, `Doubles`, `Midgame Contact`).
- **`POST /api/benchmarks/seed-stratified`** — 18 GNU Backgammon 2-ply positions (`sample_data/stratified_checkerplay_benchmark.json`).

### Confidence Intervals & Repeated Samples

Small eval sets have wide binomial variance (at `n = 18`, one trace shifts pass rate by `5.6` percentage points). NeonJudge computes **95% Wilson score intervals** on every pass rate:

- At `n_samples = 1`, standard Wilson intervals keep bounds calibrated even at `0%` or `100%`.
- At `n_samples > 1`, repeated draws on the same position are correlated. NeonJudge adjusts effective sample size via the **Kish design effect** ($n_{\text{eff}} = n / \text{deff}$) computed from within-position vs. between-position variance — avoiding falsely narrow intervals when a model repeats the same mistake on every draw.
- **Rule of thumb:** Adding more distinct positions narrows intervals far faster than increasing `n_samples` on the same positions; use `n_samples = 3`–`5` specifically to quantify stochastic variance on key ablations.

---

## 3. Local oMLX (Apple Silicon) & Cloud Runner Tuning

### Apple Silicon oMLX Best Practices

1. **Configure `OMLX_BASE_URL` for local oMLX+Splash+DFlash2:** `backend/app/config.py` defaults `OMLX_BASE_URL` to `http://127.0.0.1:8080/v1` (`OMLX_API_KEY="omlx-local"`), while the local Apple Silicon oMLX+Splash+DFlash2+Qwen4 server listens on `http://127.0.0.1:8000/v1`. Set `OMLX_BASE_URL=http://127.0.0.1:8000/v1` (and `OMLX_API_KEY`) in `backend/.env` or on the **Experiments** page (NeonJudge's backend defaults to `:8001` to avoid port collisions). When discovering models on oMLX+Splash+DFlash2, select **`Qwen4-35B-A3B-4bit`** — not the helper speculative drafter **`Qwen4-35B-A3B-Dflash2`**.
2. **Avoid raw XGID decoding spirals on reasoning models:** Prefer `structured_points` (explicit point-by-point checker list without raw XGID string) over `structured_xgid` for local reasoning models (`Qwen3`/`Qwen4` MLX quantizations). Raw XGID strings often cause reasoning models to burn thousands of hidden thinking tokens trying to reverse-engineer XGID encoding.
3. **Budget `max_tokens` above `thinking_budget_tokens`:** If your oMLX server configures a thinking cap in `model_settings.json` (e.g., `thinking_budget_tokens: 1536`, `reasoning_effort: "low"`), keep NeonJudge `max_tokens` at **`3072`–`4096`** for single-position evals (and `6144` for full match assessments in `NeonDojo`) with **Thinking** left at **Model default** (no per-request thinking override) so the model always closes `</think>` with ample budget for visible output (otherwise `CODE_NON_EMPTY` fails).
4. **Fast binary judging on oMLX:** When using a local oMLX model as a binary LLM-as-Judge, set `enable_thinking: false`, `temperature: 0.0`, and `max_tokens: 1024` for fast (~4–5s/trace) structured JSON verdicts at `$0.00`.
5. **Control `VLM MTP` when benchmarking LoRA adapters:** oMLX cannot run `VLM MTP` speculative acceleration simultaneously with a LoRA adapter. Whenever you compare a fine-tuned LoRA adapter against a base model (e.g. `gemma-4-31B · budget=0`), record a matched base-model baseline with `VLM MTP` disabled so latency and quality deltas are strictly apples-to-apples.

### OpenAI GPT-5 / GPT-6 / o-Series Reasoning Shape

In `backend/app/runners/omlx.py` (`openai_uses_reasoning_chat_shape`) and `backend/app/runners/registry.py`:

- **Reasoning chat shape:** For OpenAI `gpt-5*`, `gpt-6*`, and `o1`/`o3`/`o4` models, NeonJudge automatically sends `max_completion_tokens` (instead of `max_tokens`), omits `temperature` (avoiding HTTP `400`), and forwards `reasoning_effort` (`low` / `medium` / `high`) for both Experiment Runs and Binary LLM-as-Judge runs (`effort` on `LLMJudgeRunRequest`).
- **Effort grouping:** Just like Anthropic Claude, runs and judges group by `model_label` (e.g., `gpt-6.2-sol · effort medium` vs. `gpt-6.2-sol · effort high`).

### Anthropic Claude 4.7+ / 5.x Request Shape & Effort

In `backend/app/runners/hyperscalers.py`:

- **Adaptive thinking (Claude 4.7+, 5.x, Fable, Mythos):** Sending `temperature`/`top_p` returns HTTP `400`. NeonJudge automatically sends `thinking: {"type": "adaptive", "display": "summarized"}` and optional `output_config: {"effort": "<low|medium|high|xhigh|max>"}`, capturing summarized thinking into `thinking_trace`.
- **Legacy Claude (`<= 4.6`):** Retains `temperature` without adaptive thinking.
- **Effort grouping:** Analytics, reveals, judges, and exports group by `model_label` (e.g., `claude-opus-5-5 · effort medium` vs. `claude-opus-5-5 · effort high`) so you can plot quality vs. cost across effort levels directly.
- **Pricing (`MODEL_PRICING_PER_1M`):** Matches longest prefix first so newer rates (`claude-opus-5-5` \$4/\$20, `claude-sonnet-5-5` \$2/\$10, `claude-haiku-5-5` \$0.10/\$0.50, `claude-fable-5-2` \$8/\$40) never fall back to legacy `claude-opus-4` (\$15/\$75).
- **Watch `max_tokens` with adaptive thinking:** Higher effort levels consume significant thinking tokens (`3,500`–`6,300` output tokens per backgammon trace). Set `max_tokens >= 8192` for `medium`/`high` effort to avoid empty final text (`CODE_NON_EMPTY`).

---

## 4. Two-Tier Automated Evaluation Pipeline

Following the [Hamel Husain & Shreya Shankar Evals FAQ](methodology.md), stack evaluators in cost/determinism order:

### Tier 1 — Deterministic Code-Based Evaluators (`$0`, Instant)

Every trace automatically runs 9 checks in `backend/app/evals/code_checks.py`:

| Check ID | Failure Class Caught |
| :--- | :--- |
| `CODE_NON_EMPTY` | Empty visible text (e.g., thinking-budget exhaustion) |
| `CODE_NO_ILLEGAL_MOVE` | Opponent-blocked landings, wrong dice distances, bar-entry violations, illegal bear-offs (ignores opponent-perspective and hypothetical-roll clauses) |
| `CODE_NO_GHOST_CHECKER` | Moving a checker from an empty point |
| `CODE_TARGET_MENTIONED` | Failing to reference the target checkerplay (token-level check, not naive substring) |
| `CODE_PIP_MATH_OK` | Stated whole-board pip counts inconsistent with canonical before/after pip totals |
| `CODE_PIP_DIRECTION_OK` | `PIP_RACE_FLIP` — claiming behind/deficit when canonical pips are strictly lower both before and after the move (or vice versa), with opponent-subject and conditional guards |
| `CODE_BAR_ENTRY_OK` | Opponent rolls entering at least one checker, or two when explicitly claimed. Only points 1–6 can block entry. |
| `CODE_HIT_ROLLS_OK` | Rolls with at least one legal hit, or hits on both blots when explicitly claimed. |
| `CODE_DANCE_ROLLS_OK` | Rolls with no entry when the opponent has checkers on the bar. |

For blind **`choose_move`** runs, `backend/app/evals/move_choice.py` additionally parses the `MOVE: <notation>` line, matches it by resulting board state against engine candidates, and computes **Best Play %**, **mean equity loss**, **blunder rate (`≥ 0.080` or illegal/missing)**, and **illegal/missing rates**.

### Tier 2 — Binary LLM-as-Judge (`backend/app/evals/llm_judge.py`)

Build targeted binary judges **only** for subjective or semantic failure modes that code checks cannot catch (e.g., `PERSPECTIVE_CONFUSION`, `SCORE_BLIND`, `BOARD_HALLUC`):

1. **Train-only calibration:** `select_train_few_shot_examples` selects balanced `FAIL`/`PASS` human-labeled examples exclusively from `dataset_split == "train"`. The reviews used as examples are not judged in that run, so `train` and `all` TPR/TNR never count answers the judge was shown.
2. **Canonical board grounding:** Every judge user prompt includes `_format_point_list(board)` (exact checker counts on points `1..24`, bars, and borne-off), canonical pips, match score, Gold Key Concepts, and code-check status — preventing false-positive board-hallucination flags.
3. **Validation metrics (`Positive = Error / Fail`):**
   - $\text{TPR (Failure Recall)} = \frac{\text{TP}}{\text{TP} + \text{FN}}$
   - $\text{TNR (Pass Specificity)} = \frac{\text{TN}}{\text{TN} + \text{FP}}$
   - Reported both for the standalone Judge and for **Combined (Code + Judge)** across `all`, `train`, `dev`, and `test`.
4. **Error-analysis loop:** Inspect `FP` and `FN` disagreement lists in the Analytics Lab (or exported Narrative Markdown / CSV). Genuine judge catches (`FP` against rushed human labels) often reveal real subtle bugs like `PIP_RACE_FLIP` or inverted board perspective.
5. **Cross-judge comparability & calibration diversity:** Never compare pass rates computed by two different judge models directly (in Session #6 / Benchmark #5, identical `gemma-4-31B` outputs scored `6/18` under Claude Sonnet vs. `12/18` under OpenAI `gpt-6.2-sol · medium`). Always re-score baselines under the same judge prompt, and ensure calibration sets include both passing and failing traces from *every* model family being compared so the judge does not learn model-style shortcuts.

![LLM judge with TPR/TNR and the responses where it disagrees with the expert](assets/screenshots/07-llm-judge-lab.png)

---

## 5. Programmatic Experiment Automation

All UI workflows are backed by clean REST endpoints (see [API & Schema Reference](api-reference.md)):

```bash
# 1. Seed Real XG Blunders v2 benchmark
curl -sS -X POST http://127.0.0.1:8001/api/benchmarks/seed-xg-v2

# 2. Launch a background experiment matrix (returns immediately; poll /api/experiments/runs)
curl -sS -X POST http://127.0.0.1:8001/api/experiments/run \
  -H "Content-Type: application/json" \
  -d '{
    "benchmark_id": 5,
    "models": [
      {"provider": "omlx", "model_id": "Qwen4-35B-A3B-4bit", "max_tokens": 4096},
      {"provider": "anthropic", "model_id": "claude-sonnet-5-5", "effort": "high", "max_tokens": 8192},
      {"provider": "anthropic", "model_id": "claude-opus-5-5", "effort": "medium", "max_tokens": 8192}
    ],
    "prompt_modes": ["engine_grounded"],
    "board_reps": ["structured_points"],
    "prompt_template_ids": [],
    "n_samples": 1
  }'

# 3. Poll progress, cancel, or resume interrupted runs
curl -sS "http://127.0.0.1:8001/api/experiments/runs?benchmark_id=5"
curl -sS -X POST http://127.0.0.1:8001/api/experiments/runs/24/resume

# 4. Run a binary LLM-as-Judge on train+dev (holding out test)
curl -sS -X POST http://127.0.0.1:8001/api/judges/run \
  -H "Content-Type: application/json" \
  -d '{
    "session_id": 4,
    "judge_provider": "omlx",
    "judge_model_id": "Qwen4-35B-A3B-4bit",
    "enable_thinking": false,
    "few_shot_count": 4,
    "target_splits": ["train", "dev"],
    "labeled_only": true,
    "temperature": 0.0,
    "max_tokens": 1024
  }'

# 5. Export finalized session for offline notebook analysis
curl -sS http://127.0.0.1:8001/api/export/session/4/csv -o session_4.csv
curl -sS http://127.0.0.1:8001/api/export/session/4/narrative.md -o session_4_report.md
```

---

## 6. Evaluating External Production Systems (`NeonDojo` → `NeonJudge`)

Following the **single source of truth** principle, production prompt templates and deterministic position-facts builders (`position_facts.rs`, `BASE_SYSTEM_PROMPT` — exact pip counts, race deltas, blot/prime/anchor/bearing-off flags) belong in the **application under test** (`NeonDojo`), while **NeonJudge** owns benchmarks, all 9 deterministic code evaluators, blinded Open → Axial Coding, Pass-All analytics, and Binary LLM-as-Judge.

### Round-Trip Workflow (CLI, API, or Experiments Page)

1. **Export benchmark inputs** from NeonJudge (`GET /api/benchmarks/{benchmark_id}/export-inputs` or the **Responses from another app** card → **Export positions (.json)** on **Experiments**):
   ```bash
   curl -sS http://127.0.0.1:8001/api/benchmarks/5/export-inputs -o benchmark_5_inputs.json
   ```
   The manifest uses `"schema_version": "1.0"` (`benchmark_id`, `benchmark_name`, `description`, `item_count`, `items[]`). Each item includes `benchmark_item_id`, `dataset_split`, `framing_mode`, `xgid`, `dice` (`[d1, d2]`), `match_length`, `away_player`, `away_opp`, `crawford`, `cube_value`, `cube_owner`, `target_move`, `contrast_move`, `recorded_move`, `best_move`, `equity_loss`, `archetype_tags`, `gold_checklist`, `board` (canonical 26-slot player-on-roll `points`: index `0` opponent bar `<= 0`, `1..24` player moving `24 → 1` `> 0` and opponent moving `1 → 24` `< 0`, index `25` player bar `>= 0`), and engine `candidates`.
2. **Generate traces in `NeonDojo`** using `NeonDojo`'s production `neonjudge_eval` CLI (which uses `NeonDojo`'s exact `BASE_SYSTEM_PROMPT`, `position_facts.rs`, `position_explainer.rs`, and provider settings):
   ```bash
   # Direct round-trip (fetch inputs from NeonJudge, run NeonDojo pipeline, push traces back)
   cargo run --locked -p neondojo --bin neonjudge_eval -- \
     --fetch http://127.0.0.1:8001 --benchmark-id 5 \
     --prompt-mode engine_grounded \
     --out benchmark_5_traces.json \
     --push http://127.0.0.1:8001

   # Or offline from an exported JSON file (then upload via Import responses (.json) in the UI)
   cargo run --locked -p neondojo --bin neonjudge_eval -- \
     --inputs benchmark_5_inputs.json \
     --prompt-mode engine_grounded \
     --out benchmark_5_traces.json
   ```
3. **Import finished traces back into NeonJudge** (`POST /api/experiments/import-traces` or **Responses from another app** → **Import responses (.json)** on **Experiments**):
   ```bash
   curl -sS -X POST http://127.0.0.1:8001/api/experiments/import-traces \
     -H "Content-Type: application/json" \
     -d '{
       "benchmark_id": 5,
       "source_app": "neondojo",
       "model_provider": "omlx",
       "model_id": "Qwen4-35B-A3B-4bit",
       "effort": null,
       "prompt_label": "neondojo-checker-explainer-v1+facts-v1",
       "prompt_mode": "engine_grounded",
       "board_rep": "neondojo_facts_v1",
       "framing_mode": "item_default",
       "metadata": {
         "neondojo_version": "3.0.0",
         "facts_schema_version": "1.0",
         "base_system_prompt_version": "base-v1",
         "explainer_template_version": "neondojo-checker-explainer-v1"
       },
       "traces": [
         {
           "benchmark_item_id": 73,
           "sample_index": 0,
           "rendered_prompt_text": "...",
           "response_text": "...",
           "thinking_trace": null,
           "latency_ms": 1820,
           "tokens_per_sec": 84.2,
           "input_tokens": 640,
           "output_tokens": 210,
           "thinking_tokens": 900,
           "cost_usd": 0.0
         }
       ]
     }'
   ```
   Imported runs appear in the **Experiment Runs** table with an **`imported`** badge and display `prompt <prompt_label>` automatically (via `ExperimentRun.prompt_label` fallback when no NeonJudge prompt template snapshot is present).

### Contract Guarantees

- **Flexible matching:** Each trace matches a `BenchmarkItem` by `benchmark_item_id` (recommended) or by `xgid` (including automatic canonicalization of `turn=-1` XGIDs). Unmatched items or duplicate `(benchmark_item_id, sample_index)` entries fail fast with `HTTP 422`.
- **Identical scoring pipeline:** Every imported trace runs through `run_code_checks` (`CODE_NON_EMPTY`, `CODE_NO_ILLEGAL_MOVE`, `CODE_NO_GHOST_CHECKER`, `CODE_TARGET_MENTIONED`, `CODE_PIP_MATH_OK`, `CODE_PIP_DIRECTION_OK`, `CODE_BAR_ENTRY_OK`, `CODE_HIT_ROLLS_OK`, `CODE_DANCE_ROLLS_OK`), `<think>` tag extraction, and — for `framing_mode: "choose_move"` — `score_move_choice` equity-loss scoring (enforcing `prompt_mode: "position_only"` and excluding `before_after_diff`).
- **Full Studio integration:** `prompt_label` (e.g., `neondojo-checker-explainer-v1+facts-v1` vs. a v2/v3 prompt) and `effort` (omit or `null` for oMLX so server-side `model_settings.json` governs reasoning) group natively in Runs, Review (with strict server-side blinding), Results, prompt version comparisons, LLM-as-Judge, and Narrative/CSV/JSON exports.

For a complete empirical walkthrough of this NeonDojo ↔ NeonJudge loop—including how a 54-trace blinded review drove `FACTS_SCHEMA v1.1`, `explainer v3`, `100%` code-check TNR, and our local Qwen4 vs. Claude Sonnet 5.5 findings—see [Case Study: Session #6 (Qwen4 vs. Sonnet 5.5)](case-study-session6.md).

---

## MLX LoRA distillation

Before paying for teacher responses, audit the full source directory offline. Include the original benchmark matches so the audit can verify their XGIDs. It excludes complete dev/test matches and renamed copies, then compares each candidate and its legal successors in both orientations against all benchmark items and the held-out matches.

```bash
python backend/scripts/lora_distill.py audit \
  --xg-dir sample_data --out backend/data/lora_pilot/manifest.json
```

In the bundled corpus, eight of nine matches contribute dev/test positions. Of the 16 remaining candidates, two overlap known benchmark items. The other 14 come from a single match. This audit is for review only. The formatter refuses it. Collect independent matches and freeze disjoint train, validation and test sources before generating labels. Check external suite archives separately. The legacy extraction filter checks only position identity, and the formatter's random validation fraction cannot ensure match separation.

1. **Extract positions from independently screened matches.** The five displayed engine candidates include the played contrast move even when it ranked lower. The manifest retains its original rank.
   ```bash
   python backend/scripts/lora_distill.py extract \
     --xg-dir /path/to/independent/train \
     --min-blunder 0.030 \
     --out /tmp/lora_distill_inputs.json
   ```
2. **Generate teacher traces through NeonDojo's exact production prompt pipeline** (`neonjudge_eval --inputs /tmp/lora_distill_inputs.json --prompt-mode engine_grounded --out /tmp/lora_teacher_traces.json`) so train and serving prompt formats match byte-for-byte.
3. **Filter and check sequence lengths.** Run `format` in the same MLX-LM environment you will use for training (tested with `mlx-lm==0.32.2`). Supply the local model directory containing the tokenizer and chat template. The holdout, code and optional judge filters run first.

   ```bash
   python backend/scripts/lora_distill.py format \
     --model "/path/to/gemma-4-31B-it-MLX-4bit" \
     --manifest /tmp/lora_distill_inputs.json \
     --traces /tmp/lora_teacher_traces.json \
     --max-seq-length 4096 \
     --out-dir backend/data/lora_distill
   ```

   MLX tokenizes every retained training and validation chat with `mask_prompt: true`, including the assistant reply and template tokens. This uses the local tokenizer only. The default limit of 4,096 tokens also sets `max_seq_length` in the generated YAML. The command reports the maximum prompt and full sequence lengths for each split.

   If a reply would be cut off, the command reports the number of oversized examples and the longest sequence. An empty training set, invalid mask or mismatch between the generation prefix and the full chat also stops the export. A template that inserts an empty thought channel only during generation can otherwise mask the first answer tokens. Existing files stay untouched on validation failure. Shorten the inputs or increase the limit within your memory budget, then rerun `format`. Regenerate the dataset whenever you change the model, template or limit.

   A successful export writes `train.jsonl`, `valid.jsonl` and `mlx_lora_config.yaml`. The configuration directs training to save adapters under the output directory. Use a separate output directory for each model.

4. **Fine-tune with `mlx-lm`** (`python -m mlx_lm.lora --config backend/data/lora_distill/mlx_lora_config.yaml`), serve the adapted model in oMLX, and evaluate strictly on Benchmark #5's held-out `test` split.
   - **Early-update stability:** MLX's Adam omits bias correction by default, so the first 100 updates are roughly 3–6× larger than `learning_rate`. The generated YAML sets `bias_correction: true`, warms up over the first 10% of updates and saves every 20 iterations. Corrected updates delay an early collapse but do not prevent it: the first Gemma pilot wrote unreadable text after 12 iterations, and a rerun with bias correction, a two-update warmup and a constant rate was readable at 24 and unreadable at 48. The generated schedule has not been trained yet. Generate a few free answers from the earliest checkpoints before you continue a long run. Teacher-forced loss kept falling through the collapse and did not reveal it.
   - **Tip — Comparable mid-training validation loss:** `mlx-lm` reshuffles validation examples on each pass; fix a small deterministic validation subset (e.g., 10 examples from `valid.jsonl`) before training if you want clean checkpoint-to-checkpoint loss curves without touching the held-out benchmark.
   - **Tip — Matched `VLM MTP` baseline:** Because oMLX disables `VLM MTP` when a LoRA adapter is attached, evaluate the base model with `VLM MTP` disabled alongside the adapter so speed and quality gains are measured on identical serving settings.
   - **Scope reminder:** Single-position checkerplay distillation improves single-move explanations; evaluate full multi-decision Match Assessments separately (`NeonJudge-5up`) before shipping an adapter for end-to-end match coaching.
