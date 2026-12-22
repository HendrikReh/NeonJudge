# Providers, Local oMLX & Prompt Matrix

NeonJudge treats **Model (and Effort) × Prompt Version × Prompt Mode × Board Representation × Samples** as a controlled experiment matrix so you can diagnose *why* a model hallucinates and whether prompt or representation fixes eliminate errors.

## Local Apple Silicon Models via oMLX

NeonJudge connects directly to any OpenAI-compatible **oMLX** server running on Apple Silicon (`backend/app/config.py` defaults `OMLX_BASE_URL` to `http://127.0.0.1:8080/v1` and `OMLX_API_KEY` to `"omlx-local"`; override in `backend/.env` or **2. Experiment Runner**):

1. Start oMLX locally with your MLX models — the Apple Silicon oMLX+Splash+DFlash2+Qwen4 setup listens on `http://127.0.0.1:8000/v1` (NeonJudge's backend defaults to `:8001` so `:8000` stays free).
2. In **2. Experiment Runner**, set `OMLX_BASE_URL` to `http://127.0.0.1:8000/v1` (or your custom port), add `OMLX_API_KEY` if configured, and click **Discover** (`GET /v1/models`).
3. Click any discovered model to add it to the matrix (when running oMLX+Splash+DFlash2, select **`Qwen4-35B-A3B-4bit`** — not the helper speculative drafter **`Qwen4-35B-A3B-Dflash2`**). NeonJudge records `tokens/sec`, wall-clock latency, separated `<think>` / `reasoning_content` traces, and `$0` local inference cost.
4. **Thinking budget tip:** Keep **Thinking (oMLX)** set to **`Model Default`** (no per-request override) so server-side `model_settings.json` caps (e.g., `thinking_budget_tokens: 1536`, `reasoning_effort: "low"`) apply cleanly, and keep **Max Tokens** at `3072`–`4096` for single-position runs (`6144` for full match assessments in `NeonDojo`) so the model always closes `</think>` with budget left for the visible answer. Prefer `structured_points` for reasoning models to avoid XGID-decoding spirals.
5. **LoRA adapter & `VLM MTP` tip:** oMLX disables `VLM MTP` acceleration whenever a LoRA adapter is attached. When benchmarking a local LoRA adapter (e.g., `gemma-4-31B` at `thinking_budget=0`), also run a matched base-model baseline with `VLM MTP` turned off so latency comparisons stay apples-to-apples.

## Running the Matrix in the Background

**Run Experiment(s)** queues one run per matrix cell and returns immediately; the **Experiment Runs** table polls progress (`responses / expected_responses`) while runs are `queued` or `running`.

- **Concurrency:** calls run in parallel up to a per-provider limit — `1` for local oMLX (avoids Apple Silicon KV-cache contention), `3` for cloud providers — shared across all runs.
- **Retries:** transient provider errors (HTTP 429, 5xx, timeouts, dropped connections) are retried up to 3 times with exponential backoff; permanent errors such as a bad API key are stored (with secrets redacted) on the response at once.
- **Cancel** stops new calls for a run; calls already in flight still store their response.
- **Resume** re-queues a `cancelled`, `interrupted`, or `failed` run and generates only the items that have no response yet. Runs a stopped server left `queued` or `running` are marked `interrupted` at next startup.

## Hyperscaler APIs & Built-In Mock Provider

- **Anthropic (`anthropic`):** Messages API with vision support, refusal detection (`stop_reason == "refusal"`), and automatic request-shape routing:
  - **Claude 4.7+, 5.x, Fable, Mythos** (e.g., `claude-sonnet-5-5`, `claude-opus-5-5`, `claude-haiku-5-5`, `claude-fable-5-2`): Sends `thinking: {"type": "adaptive", "display": "summarized"}` and optional `output_config: {"effort": "low" | "medium" | "high" | "xhigh" | "max"}` (no `temperature`, which returns HTTP 400 on these models). Analytics, reveals, judges, and exports group by `model_label` (including effort).
  - **Legacy Claude (`<= 4.6`):** Sends standard `temperature` sampling.
- **OpenAI / OpenRouter:** OpenAI-compatible chat completions + vision image attachments. For OpenAI `gpt-5*`, `gpt-6*`, and `o1`/`o3`/`o4` reasoning models, NeonJudge automatically switches to `max_completion_tokens`, omits `temperature`, and forwards `reasoning_effort` (`low` / `medium` / `high`) for both experiment runs and binary judges, grouping analytics by `model_label` (including effort).
- **Google Gemini:** `generateContent` API using the `x-goog-api-key` header (never URL query strings), separated `thought` parts, and inline PNG image support.
- **Mock Provider (`mock`):** Built-in offline models (`demo-grandmaster-opus`, `demo-local-quant-omlx`, `demo-concise-gemini`) simulating accurate and hallucinating outputs for instant testing.

## Versioned Prompt Templates (`Prompts` Tab)

Use the **Prompts** tab (`GET/POST/DELETE /api/prompts`) to iterate on checkerplay system prompts and task wording:

- **Immutable versions:** Editing a prompt saves a new version (`v1`, `v2`, …) with an optional version note.
- **Matrix ablations:** Pick one or more saved prompt versions (`prompt_template_ids`) in **2. Experiment Runner** (leaving none checked uses the built-in wording). Analytics groups leaderboard rows by `prompt_label` and surfaces a **Prompt Version Ablation** comparison panel.
- **Run snapshots:** Each run copies the exact `PromptText` it used into `params_json`, so deleting a version or whole prompt never breaks historical runs.
- **Code-enforced isolation:** Engine analysis, board formatting, and `choose_move` blinding are assembled by code; `task_choose` is validated to forbid `{target_move}` and `{contrast_move}` placeholders.

## Prompt Modes (Strict Isolation)

| Mode | What the LLM sees | What it tests |
| :--- | :--- | :--- |
| `position_only` | Board state, dice roll, match score, cube state, target move(s) (or no moves in `choose_move`) — **zero engine numbers** | Raw spatial board reading & strategic backgammon understanding |
| `engine_grounded` | Adds top engine candidate moves, equities, equity diffs, and Win/Gammon/BG % | Pedagogical translation of engine math into human coaching |

## Board Representation Axis (5 Representations)

| Key | Representation | Purpose |
| :--- | :--- | :--- |
| `structured_points` | Explicit point-by-point checker lists + pip counts (**no raw XGID**) | Cleanest symbolic baseline for reasoning models (avoids XGID decoding loops) |
| `structured_xgid` | Structured point lists + Reference XGID footer | Tests models that understand XGID notation natively |
| `ascii_board` | Classic GNUbg-style ASCII board diagram | Tests spatial ASCII pattern recognition |
| `before_after_diff` | Explicit **Before** and **After** states + hits & resulting blots (excluded from `choose_move`) | Tests whether removing mental board-update arithmetic eliminates blot hallucinations |
| `vision_png` | Server-rendered high-contrast 720×500 PNG (with arrows in explain mode; arrow-free in `choose_move`) | Evaluates vision-capable hyperscalers and local oMLX VLMs |

## External System Traces (`NeonDojo` → `NeonJudge`)

To evaluate production prompts owned by an external app (such as `NeonDojo`'s `BASE_SYSTEM_PROMPT` + `position_facts.rs` pipeline) without duplicating them inside NeonJudge, use the **External System Traces (NeonDojo → NeonJudge)** card (**Export Inputs (.json)** / **Import Traces (.json)**) in **2. Experiment Runner** or the REST endpoints `GET /api/benchmarks/{id}/export-inputs` and `POST /api/experiments/import-traces`. Imported runs are badged **`imported`**, group by `prompt_label`, and run through all 9 deterministic code checks identically to native runs — see [ML Engineer Guide — Evaluating External Production Systems](ml-engineer-guide.md#6-evaluating-external-production-systems-neondojo--neonjudge).

---

## API Cost Telemetry & Pricing Maintenance

NeonJudge estimates per-trace and per-run USD cost locally using the `[pricing]` table in `backend/neonjudge.toml` (`[input_per_1M, output_per_1M]`):

- **Longest-prefix matching:** `estimate_cost_usd()` in `backend/app/runners/base.py` matches the longest key in `[pricing.models]` that `model_id` starts with, up to a separator (so `"claude-opus-5-5"` wins over `"claude-opus-5"`, and `o3` does not match `turbo3`). An OpenRouter `vendor/` prefix is ignored, and `4.8` and `4-8` count as the same version. Unlisted cloud models fall back to `[pricing].fallback` (`$2.00 / $8.00`), while local `omlx` and `mock` runs are always `$0.00`.
- **Reasoning / thinking token billing:** OpenAI `completion_tokens` and Anthropic `output_tokens` already include reasoning tokens. Google Gemini reports `thoughtsTokenCount` separately from `candidatesTokenCount`, so `backend/app/runners/hyperscalers.py` bills `output_tokens + thinking_tokens` at the output rate.
- **Periodic pricing updates:** Cloud API rates change frequently (including expiring promotional rates, e.g., `gemini-3.8-flash` introductory pricing through `2026-12-31`). Refresh `[pricing.models]` and bump `[pricing].as_of` in `backend/neonjudge.toml` before cutting a release or launching a new multi-provider sweep using the **[AI Cost Calculator](https://www.ai-toolbox.co/tools/ai-cost-calculator)** alongside official OpenAI, Anthropic, and Google pricing docs.
