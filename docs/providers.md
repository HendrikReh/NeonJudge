# Providers, Local oMLX & Prompt Matrix

NeonJudge treats **Model × Prompt Mode × Board Representation** as a controlled experiment matrix so you can diagnose *why* a model hallucinates and whether prompt/representation fixes eliminate errors.

## Local Apple Silicon Models via oMLX

NeonJudge connects directly to any OpenAI-compatible **oMLX** server running on Apple Silicon (default `http://127.0.0.1:8080/v1`):

1. Start oMLX locally with your MLX models.
2. In **2. Experiment Runner**, enter your oMLX base URL and click **Discover** (`GET /v1/models`).
3. Click any discovered model to add it to the matrix. NeonJudge records `tokens/sec`, wall-clock latency, separated `<think>` / `reasoning_content` traces, and `$0` local inference cost.

## Running the Matrix in the Background

**Run Experiment(s)** queues one run per model × prompt mode × board representation and returns at once; the **Experiment Runs** table polls progress (`responses / items`) while runs are `queued` or `running`.

- **Concurrency:** calls run in parallel up to a per-provider limit — 1 for local oMLX (one model serves one request at a time), 3 for cloud providers — shared across all runs.
- **Retries:** transient provider errors (HTTP 429, 5xx, timeouts, dropped connections) are retried up to 3 times with exponential backoff; permanent errors such as a bad API key are stored on the response at once.
- **Cancel** stops new calls for a run; calls already in flight still store their response.
- **Resume** re-queues a `cancelled`, `interrupted` or `failed` run and generates only the items that have no response yet. Runs a stopped server left `queued` or `running` are marked `interrupted` at the next start.

## Hyperscaler APIs & Built-In Mock Provider

- **OpenAI / OpenRouter:** Standard OpenAI-compatible chat completions + vision image attachments.
- **Anthropic:** Messages API with separated `thinking` block extraction and vision support.
- **Google Gemini:** `generateContent` API with separated `thought` parts and inline PNG image support.
- **Mock Provider (`mock`):** Built-in offline models (`demo-grandmaster-opus`, `demo-local-quant-omlx`, `demo-concise-gemini`) simulating realistic accurate and hallucinating outputs for instant testing.

## Prompt Modes (Strict Isolation)

| Mode | What the LLM sees | What it tests |
| :--- | :--- | :--- |
| `position_only` | Board state, dice roll, match score, cube state, target move(s) — **zero engine numbers** | Raw spatial board reading & strategic backgammon understanding |
| `engine_grounded` | Adds top engine candidate moves, equities, equity diffs, and Win/Gammon/BG % | Pedagogical translation of engine math into human coaching |

## Board Representation Axis

| Key | Representation | Purpose |
| :--- | :--- | :--- |
| `structured_xgid` | XGID + explicit point-by-point checker lists + pip counts | Clean symbolic baseline |
| `ascii_board` | Classic GNUbg-style ASCII board diagram | Tests spatial ASCII pattern recognition |
| `before_after_diff` | Explicit **Before** and **After** states + hits & resulting blots | Tests whether removing mental board-update arithmetic eliminates blot hallucinations |
| `vision_png` | Server-rendered high-contrast 720×500 PNG with numbered arrows | Evaluates vision-capable hyperscalers and local oMLX VLMs |
