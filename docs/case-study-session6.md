# Case Study: Session #6 Blinded Review — Local Qwen4 vs. Claude Sonnet 5.5

This case study documents a complete, real-world **Open Coding → Axial Coding → Engineering Fix → Verification** cycle across **NeonJudge** and **[NeonDojo](https://hendrikreh.github.io/neondojo/)** on **Benchmark #5 (`Real XG Blunders v2` — 18 authentic 13-point eXtremeGammon tournament blunders)**.

It illustrates three high-leverage lessons for anyone building or evaluating local LLM pipelines with NeonJudge:

1. **Why blinded human review is non-negotiable:** Before unblinding, naive code-check pass rates made local `Qwen4-35B-A3B-4bit` (`83.3%`) look *better* than `Claude Sonnet 5.5` (`66.7%`)—inverting the true **0% vs. 100%** Grandmaster verdict.
2. **How emergent axial failure modes translate 1-to-1 into deterministic code:** All 7 recurring model failure modes became Rust deterministic facts (`FACTS_SCHEMA v1.1` + `explainer v3`) in NeonDojo, while all 6 evaluator false positives became surgical regex/classifier fixes in NeonJudge (raising code-check **TNR from 66.7% → 100.0%**).
3. **What it really takes to bring local Qwen4 closer to frontier models:** Separating serving/thinking-budget bugs (solved), deterministic fact-lookup bugs (largely solved: code-check pass rate `33.3% → 88.9%`), and the residual 3B-active-parameter spatial/causal reasoning ceiling (still open, with concrete paths forward).

---

## 1. The "Metric Illusion" Exposed by Blinded Review

**Session #6** evaluated 3 runs × 18 positions = **54 strictly server-side blinded traces** (`GET /api/reviews/sessions/6` with `model_id = null` and shuffled `Response A / B / C` aliases):

| Metric (Benchmark #5 · 18 Real XG Blunders) | Claude Sonnet 5.5 (`Run #25`, `structured_points`, `effort=high`) | Qwen4-35B-A3B-4bit (`Run #28`, NeonDojo `v2+facts-v1`, `engine_grounded`) | Qwen4-35B-A3B-4bit (`Run #29`, NeonDojo `v2+facts-v1`, `position_only`) |
| :--- | :---: | :---: | :---: |
| **Pre-Session-#6 Code-Check Pass Rate** | **12 / 18 (66.7%)** *(looked worst)* | **15 / 18 (83.3%)** *(looked best)* | **15 / 18 (83.3%)** *(looked best)* |
| **Blinded Human Expert Pass Rate** | **18 / 18 (100.0%)** | **0 / 18 (0.0%)** | **0 / 18 (0.0%)** |
| **Blinded Ranking (`#1` / `#2` / `#3`)** | **18 × `#1`** · 0 × `#2` · 0 × `#3` | 0 × `#1` · 9 × `#2` · 9 × `#3` | 0 × `#1` · 9 × `#2` · 9 × `#3` |
| **Code-Check False Positives (`non_model_issue`)** | **6 / 6** *(all 6 were evaluator bugs)* | 0 | 0 |
| **Post-PR-#37 Code-Check Pass Rate** | **18 / 18 (100.0%)** | 17 / 18 (94.4%) | 15 / 18 (83.3%) |
| **Avg Latency / Total Cost (18 items)** | 53.5 s / **$1.16** | 14.9 s / **$0.00** | 15.0 s / **$0.00** |

!!! important "Core Evals FAQ takeaway validated in practice"
    Optimizing purely against uncalibrated automated checks would have shipped a **0% human-pass** local prompt over a **100% human-pass** baseline. Session #6 exposed two simultaneous evaluator failure modes:

    - **Low Specificity (`TNR = 66.7%`)** penalized Sonnet 5.5 for writing rich Grandmaster explanations (follow-up roll bullets, blocked-move proofs, single-checker 24-pip hit math, adjacent point-pair shorthand).
    - **Low Sensitivity (`TPR = 16.7% → 11.1%`)** confirmed that lexical code checks alone cannot catch deeper spatial, directional, or strategic hallucinations—which is why NeonJudge pairs zero-cost code checks with a train-calibrated **Binary LLM-as-Judge** (see [Methodology](methodology.md)).

```mermaid
flowchart LR
    S6["Session #6 Blinded Review\n54 Traces · 18 Real XG Blunders\nSonnet 18/18 vs Qwen4 0/18"]
    AC["Axial Coding\n7 Emergent Model Failure Modes\n+ 6 Code-Check False Positives"]
    NJ["NeonJudge Fixes\nPR #32, #34, #35, #36, #37\nCode TNR 66.7% -> 100%\nCalibrated Sonnet Judge (TPR 100%)"]
    ND["NeonDojo Fixes\nFACTS_SCHEMA v1.1 + Explainer v3\n(bgtutor-4eh / 428ea5da)"]
    R31["Run #31 Verification\nQwen4 v3+facts-v1.1\nCode Pass 16/18 (88.9%)\nCalibrated Judge: 0/18 PASS"]

    S6 --> AC
    AC --> NJ
    AC --> ND
    NJ --> R31
    ND --> R31
```

![NeonJudge Per-Position Ranking & Unblinding modal on Session #6 (Pos 10/18): Claude Sonnet 5.5 ranked #1 (PASS) vs. both local Qwen4 runs ranked #2 and #3 (FAIL)](assets/screenshots/09-session6-rank-reveal.png)

---

## 2. The 7 Emergent Failure Modes (Axial Coding)

Open-coding all 36 blinded Qwen4 traces (Run #28 `engine_grounded` + Run #29 `position_only`) surfaced **7 distinct, recurring failure modes**. Five new modes (`DIRECTION_FLIP`, `SHOTS_OWNER_FLIP`, `DICE_COUNT_SLIP`, `ANCHOR_MISUSE`, `POST_HOC_SPIN`) were added to Benchmark #5's Axial Coding taxonomy alongside `BOARD_HALLUC`, `ILLEGAL_MOVE`, `PIP_RACE_FLIP`, and `SCORE_BLIND`:

| # | Axial Failure Mode | Severity | Run #28 (EG) | Run #29 (PO) | Total / 36 | Representative Session #6 Failures |
| :-: | :--- | :---: | :---: | :---: | :---: | :--- |
| 1 | **`BOARD_HALLUC`** | Blocker | 15 / 18 | 12 / 18 | **27 / 36** | Calling a lone `7`-point blot a "made 7-point" (Pos 5); claiming `6/2* 2/1` "makes the 2-point" instead of `1` (Pos 6); inventing `18:4` & `20:2` after `24/20 20/18` (Pos 7); claiming "no opponent checkers in your home board" despite 3 on `1` + 1 on bar (Pos 15); calling a `3–7` 5-prime a "`6-7-8-9-10` prime" (Pos 16). |
| 2 | **`ANCHOR_MISUSE`** | Tolerable | 6 / 18 | 9 / 18 | **15 / 36** | Calling own home-board points (`2`, `3`, `5`, `6`), bar-point (`7`), midpoint (`12`/`13`), opponent's own home board, or a lone blot (`20`) an "anchor". |
| 3 | **`DIRECTION_FLIP`** | Blocker | 5 / 18 | 8 / 18 | **13 / 36** | Claiming a `3–6` prime blocks opponent checkers on `12` and `17` (Pos 11) or `6–9` blocks `12`/`17`/`18` (Pos 17) when the opponent moves `1 → 24` and has already passed; claiming opponent's `12`/`17` checkers hit a `9`-blot (Pos 12); citing own `2`- or `7`-point for bar re-entry (Pos 3, 10). |
| 4 | **`DICE_COUNT_SLIP`** | Blocker | 6 / 18 | 7 / 18 | **13 / 36** | Basic dice/checker miscounts despite seeing the roll: `6-4` moves "four checkers" (Pos 1); `3-2` advances "11 pips" or "2 pips" (Pos 4); `3-3` advances "8 pips" instead of 12 (Pos 11); `2-1` advances "5 pips" (Pos 13); `4-1` advances "4 pips" (Pos 15); calling `6-3` "the 4 and 3" (Pos 16). |
| 5 | **`POST_HOC_SPIN`** | Blocker | 4 / 18 | 3 / 18 | **7 / 36** | Spinning structural drawbacks as strengths (praising a 4-checker stack on `6` as "strengthening", Pos 1); inverting bear-off priority ("2-point is the point you empty first", Pos 3; "3-point is closer to bearing off than 1-point", Pos 9). |
| 6 | **`SCORE_BLIND`** *(Gammon/Score Misread)* | Blocker / Tol. | 4 / 18 | 1 / 18 | **5 / 36** | Citing raw Kazaross-XG2 gammon values (`0.627` vs `0.308`) when both sides had already borne off (Pos 2); citing "gammon-avoidance" at Crawford `13a–1a` where losing a gammon costs zero extra (Pos 13); ignoring an 8-cube at `12a–12a` (Pos 9). |
| 7 | **`SHOTS_OWNER_FLIP`** | Blocker | 2 / 18 | 0 / 18 | **2 / 36** | Misreading `hitting_rolls_after=19/36` as "*your* return-hitting options" (Pos 10) and `33/36` as "*hitting rolls back against the opponent*" (Pos 14) instead of opponent shots *against your blots*. |

Notably, **Run #28 (`engine_grounded`) and Run #29 (`position_only`) failed at the exact same rate** (`0/18` each, tied `9–9` in `#2` vs. `#3` rankings). Supplying engine equities alone did not repair board-reading or directional geometry errors.

![NeonJudge 3. Open Coding Review on Session #6 (Pos 10/18): SVG backgammon board with move trajectory arrows, rendered response with move chips, Open Coding Journal, and tagged Blocker failure mode](assets/screenshots/08-session6-open-coding.png)

---

## 3. Translation into NeonDojo (`FACTS_SCHEMA v1.1` + `Explainer v3`)

Following the suite boundary (NeonDojo owns production prompts and deterministic position facts; NeonJudge owns benchmarks and evaluation), every one of the 7 axial failure modes was translated 1-to-1 into deterministic Rust facts in NeonDojo's `backend/src/position_facts.rs` (`FACTS_SCHEMA_VERSION = "1.1"`, commit `428ea5da`) and prompt grounding in `base_system_prompt.txt` + `position_explainer_prompt.txt` (`neondojo-checker-explainer-v3+facts-v1.1`):

| Session #6 Failure Mode | Root Cause in `v2 + facts v1.0` | Concrete Fix in NeonDojo `v3 + facts v1.1` |
| :--- | :--- | :--- |
| **`BOARD_HALLUC`** | Move deltas listed `made=[...]` / `broken=[...]`, forcing the LLM to mentally reconstruct the after-board, prime span, and home points. | Added exact `after_player_points` (`24 → 1` occupancy after the move), `after_prime_range` (e.g. `4 (6-9)`), `after_home_points_list`, `borne_off_count`, and `after_stacks_4plus` to every `MoveDeltaFacts`. |
| **`DIRECTION_FLIP`** | `blots_after=[5, 22]` omitted which opponent checkers sit behind each blot; models forgot opponent moves `1 → 24`. | Added `BlotExposure` (`after_blot_exposures`): computes exact `opponent_shooters_behind` (`q < blot_point` + bar `0`) and renders `blot 11: opp behind [4]` or `blot 5: UNHITTABLE (all opp checkers past)`. Added inline `(opponent moves 1->24)` and explicit directional rules in `BASE_SYSTEM_PROMPT`. |
| **`SHOTS_OWNER_FLIP`** | `hitting_rolls_after=19/36` was owner-ambiguous and read backwards. | Renamed to **`opp_shots_against_you`** in `Structure:` and `Move Deltas`, with an explicit header note (`opp_shots_against_you = opponent's hitting rolls against YOUR blots`). |
| **`DICE_COUNT_SLIP`** | Bare `Dice to play: 3-3` left roll totals and checker counts to mental math. | Enriched to `Dice to play: 3-3 (double, 4 dice, 12 pips total, moves 1-4 checkers)` (or `non-double, 2 dice, N pips total, moves 1-2 checkers`) plus exact `checkers_moved` per move delta. |
| **`ANCHOR_MISUSE`** | `anchors=[...]` lacked side qualification and omitted opponent anchors in your home board. | Renamed to `player_anchors_in_opp_home` and added `opp_anchors_in_your_home`; codified strict anchor and bar-reentry (`24–19`) definitions in `explainer v3`. |
| **`SCORE_BLIND` / Gammon Misread** | Raw Kazaross-XG2 gammon values (`0.627`) were printed even after a side bore off or reached 1-away / Crawford. | Deterministic suppression: renders `IMPOSSIBLE (opponent/player already bore off)` when `borne_off > 0` and `0.000 (opponent 1-away; losing a gammon costs zero extra)` at 1-away/Crawford. |
| **`POST_HOC_SPIN`** | Heavy stacks were unmarked, inviting rationalization. | Added `after_stacks_4plus=[6:4]` plus explicit anti-spin instruction (*never spin a drawback as a strength*). |

Earlier in the same Benchmark #5 eval cycle (commit `d2bee9f0`, `explainer v2`), NeonJudge trace inspection had also caught a Rust bug in `move_delta_from_local`: hit-and-run plays (`6/2* 2/1`) leave point `2` empty (`local_after[2] == 0`), so checking `local_before[p] == -1 && local_after[p] > 0` missed the hit until changed to `>= 0`.

---

## 4. Translation into NeonJudge (Evaluator & Studio Upgrades)

Session #6 audited NeonJudge's own evaluation harness and produced five concrete PRs:

### 4.1 Eliminating All 6 Code-Check False Positives (`TNR: 66.7% → 100.0%`)

Re-scoring Session #6's 54 traces against `HEAD` after **PR #32**, **PR #34**, and **PR #37** lifted deterministic code-check specificity on human-passing traces from **12/18 (66.7%)** to **18/18 (100.0%)** with **zero** false positives on Claude Sonnet 5.5 (`Run #25`), locked down with regression tests in `backend/tests/test_code_evals_and_prompts.py`:

| Session #6 FP Trace | False-Flagged Phrase | Code Check | Surgical Fix (`backend/app/evals/code_checks.py` & `moves.py`) |
| :--- | :--- | :--- | :--- |
| **Pos 3C** (`#196`) | `- 5-2 plays 4/off 4/2` | `CODE_NO_ILLEGAL_MOVE` | Extended `_ROLL_RE` to recognize `<d1>-<d2> plays/gives/moves/hits/clears/covers` as named hypothetical rolls. |
| **Pos 4C** (`#199`) | `from 22/21 to 21/20` | `CODE_NO_ILLEGAL_MOVE` | Added `_POINT_PAIR_BEFORE_RE` guard for adjacent point-pair prose (`abs(a-b) == 1`) when `1` is not in the roll. |
| **Pos 9A** (`#212`) | `absorb 3s, 2s (3/1)` | `CODE_NO_ILLEGAL_MOVE` | Extended `_DIE_NUMBER_RE` with `\b[1-6]s\b` so plural future die references exempt legal post-target continuations. Narrowed in `#44`: the die must label the step in the same clause and match its distance, so "13/7 leaves only 6s to hit" on a 3-2 is flagged again. |
| **Pos 11C** (`#220`) | `24/21 is blocked, and 24/22 and 24/19 are blocked` | `CODE_NO_ILLEGAL_MOVE` | Added `_BLOCKED_NOTE_AFTER_RE`: exempts moves explicitly noted as blocked **only** when `reason` starts with `"Blocked:"` (ghost checkers still fail). |
| **Pos 16A** (`#233`) | `costs you 24 pips` (1-pt blot hit) | `CODE_PIP_MATH_OK` | Added `_HIT_PIP_LOSS_BEFORE_RE`: allows single-checker bar-hit penalty distances `<= 25` while still catching bogus total pip counts. |
| **Pos 18C** (`#241`) | `those 12/11 checkers` | `CODE_NO_GHOST_CHECKER` | Added `_POINT_PAIR_AFTER_RE` for adjacent point-pair nouns (`checkers/points/stacks/anchors/blots/men`). |
| **Pre-S6 / Pos 2, 6, 10** | Contrast-move `35 pips`; `**6/2\* 2/1**`; `6/6 home board` | `PIP_MATH` / `TARGET` / `ILLEGAL` | **PR #32**: accept post-contrast pips; **PR #34**: strip Markdown-escaped `\*` in `MOVE_TOKEN_RE` and skip `a == b` (`1..6`) fractions. |

### 4.2 Calibrated Binary LLM-as-Judge (`TPR = 100.0%`) & Token Budget

Because zero-cost lexical code checks intentionally stay narrow (`TPR = 11.1%` after PR #37 on semantic errors), calibrating a **Binary LLM-as-Judge** closed the recall gap:

- **Judge `max_tokens` raised (`PR #37`, `backend/neonjudge.toml`):** Increased `[defaults.judge] max_tokens` from `1024` to **`4096`** so thinking/reasoning judge models never truncate their JSON verdict.
- **Judge #3 Calibration (`claude-sonnet-5-5`, 4-shot from `train` → evaluated on held-out `dev` + `test` = 36 traces, `$0.63` total):**
  - **TPR (Error Recall): `100.0%` (24 / 24)** — caught every Qwen4 failure on unseen splits.
  - **TNR (Pass Specificity): `75.0%` (9 / 12)** — all 3 disagreements on Sonnet traces were ultra-strict valid nitpicks (e.g., calling 3 back checkers "a fourth checker back" on Pos 17, or calling 2 checkers on the 8-point "two spares" on Pos 14).
- **Why Qwen4 could not judge itself (Judges #1 & #2 on Session #4):** Using local `Qwen4-35B-A3B-4bit` as a binary judge produced **TPR = 100%, TNR = 0%** (12/12 `FAIL`) because Qwen4 hallucinated board errors inside its own judge reasoning.

### 4.3 Review Session Ergonomics (`PR #35` & `PR #36`)

- **Run-Scoped Review Sessions (`PR #35`):** Added optional `run_ids: List[int]` to `POST /api/reviews/sessions` so head-to-head reviews (Session #6: Runs `#25, #28, #29`) and single-run verifications (Session #7: Run `#31`) no longer pull in unrelated historical runs.
- **Session Selector Dropdown (`PR #36`):** Widened the header dropdown so long descriptive session names stay legible.

---

## 5. Local Qwen4 vs. Claude Sonnet 5.5: Challenges Overcome & Remaining Ceiling

Bringing **Qwen4-35B-A3B-4bit** running locally on Apple Silicon (**oMLX + Splash + DFlash2**) from unusable (`0%` visible output) to a fast, reliable local pipeline—and measuring it honestly against **Claude Sonnet 5.5**—progressed through three distinct tiers.

### Tier 1 — Serving, Speculative Decoding & Thinking-Budget Collapse (Solved)

Early local runs (`Runs #4–#9`) failed before producing a single sentence of coaching:

1. **Direct DFlash2 Drafter Calls (`409 Conflict`, Runs `#6, #7, #9`):** Calling `Qwen4-35B-A3B-Dflash2` directly returns HTTP `409 Conflict`. Always target `Qwen4-35B-A3B-4bit` and let Splash invoke DFlash2 transparently (**~115–127 tok/s**).
2. **Raw XGID Decoding Death-Spiral (`0` Visible Chars, Runs `#4, #5, #8`):** Given `structured_xgid`, Qwen4 burned **100% of its token budget inside `<think>`**—first `1,024 / 1,024` tokens, then even **`4,096 / 4,096` tokens** (`7,219` thinking chars, `0` visible chars)—trying to decode base-26 XGID characters in its head.
3. **The Fix:** Never send raw XGID or raw `absolute_board` to the LLM (use player-on-roll `structured_points` / `[CANONICAL_FACTS]`); cap server-side thinking in oMLX `model_settings.json` (`thinking_budget_enabled: true`, `thinking_budget_tokens: 1536`, `reasoning_effort: "low"`); keep `max_tokens: 4096` (`6144` for full match assessments) with **no per-request thinking override**; and keep immutable `BASE_SYSTEM_PROMPT` at byte 0 for **Splash KV-cache prefix reuse**. Result: **0% empty responses** from Run `#16` onward and latency cut from **26.8 s → 15.0 s**.

### Tier 2 — Deterministic Fact Grounding (Solved: Code-Check Pass `33.3% → 88.9%`)

| Run | Benchmark #5 Setup (18 Real XG Blunders) | Code-Check Pass | Avg Latency | Avg Think / Out Tokens | Cost | Key Takeaway |
| :-: | :--- | :---: | :---: | :---: | :---: | :--- |
| `#21` | Qwen4 · NeonJudge `structured_points` | **6 / 18 (33.3%)** | 26.8 s | 1,536 / 3,297 | $0.00 | Verbose (~5.4k chars), 7 illegal moves, 5 pip-direction flips, 3 ghost checkers. |
| `#27` | Qwen4 · NeonDojo `v1 + facts-v1` | **14 / 18 (77.8%)** | 15.4 s | 1,421 / 1,807 | $0.00 | Rust facts + concise prompt cut latency 43%, eliminated pip-direction flips (`5 → 0`). |
| `#28` | Qwen4 · NeonDojo `v2 + facts-v1` (`EG`) | **15 / 18 (83.3%)** | 14.9 s | 1,379 / 1,747 | $0.00 | Hit-and-run delta fix + strict slash-notation & anchor rules. |
| `#30` | Qwen4 · `v2 + facts-v1` (`choose_move` blind) | **4 / 18 (22.2%)** | 15.9 s | 1,536 / 1,903 | $0.00 | **9/18 (50%) illegal plays**, only **2/18 (11.1%) best**, avg equity loss `0.135`. Proved local LLM must stay engine-grounded. |
| `#31` | Qwen4 · NeonDojo `v3 + facts-v1.1` (`EG`) | **16 / 18 (88.9%)** | 15.0 s | 1,290 / 1,675 | $0.00 | Eliminated Pos 2 fake gammons, Pos 10/14 `SHOTS_OWNER_FLIP`, Pos 18 unhittable blots, Pos 3 board miscounts. |
| `#25` | **Claude Sonnet 5.5** · `structured_points` (`effort=high`) | **18 / 18 (100%*)** | 53.5 s | ~6,278 total out | $1.16 | **18 / 18 blinded human PASS** (*12/18 pre-PR #37 → 18/18 post-PR #37*). |

### Tier 3 — Effort Sweep (`Runs #32–#36`), `facts v1.2 + Verify/Self-Repair` (`Run #37`), 3-Provider Cloud Pareto Sweep (`Runs #38–#52`), and Higher-Active-Parameter Local Models (`Runs #53–#54`)

Even though Run #31 (`v3 + facts v1.1`) eliminated the targeted data-lookup failures and hit **16/18 (88.9%)** on code checks, running the calibrated Sonnet 5.5 Binary Judge (**Judge #4**) on Run #31 still returned **0 / 18 PASS** at the Grandmaster factual-reasoning bar.

To separate a **compute/thinking-budget bottleneck** from a **model-capacity bottleneck**—and then measure the gain from pre-computed tactical deltas (`FACTS_SCHEMA v1.2`: `after_prime_blocks_opp_points`, `opp_bar_entry_after`, match-winning `Cube stakes`, `opp_home_points_list`, `opp_longest_prime`) plus a local `<2 ms` deterministic verify → self-repair loop (`--max-repairs 1`)—we ran `Runs #32–#54` across **OpenAI GPT-6 / GPT-5.4**, **Anthropic Claude 5.5**, **Google Gemini 3.1 / 3.8 / 4**, and **local oMLX Qwen4 / Gemma 4** on Benchmark #5, scored by the same `claude-sonnet-5-5` Binary Judge rubric calibrated in Judge `#3` (`max_tokens=4096`, `0` errors; Judges `#9–#13` additionally included deterministic `Cube & Match Stakes` facts from `NeonJudge-8iu`):

| Run | Provider · Model & Effort | Prompt / Facts / Repair | Avg Think / Out | Avg Latency | Code-Check Pass | Judge PASS (all 18) | Judge PASS (`dev+test`) | Cost (18) |
| :-: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`#51`** | **OpenAI `gpt-6.2-sol · medium`** | **NeonDojo `v4 + facts v1.2`** | **63 / 359** | **6.3 s** | **18 / 18 (100%)** | **17 / 18 (94.4%)** | **11 / 12 (91.7%)** | **$0.16** |
| **`#44`** | **Anthropic `claude-opus-5-5 · high`** | **NeonDojo `v4 + facts v1.2`** | **1,688 total out** | **17.2 s** | **18 / 18 (100%)** | **17 / 18 (94.4%)** | **11 / 12 (91.7%)** | **$0.88** |
| **`#52`** | **OpenAI `gpt-6.3-astra · medium`** | **NeonDojo `v4 + facts v1.2`** | **7 / 352** | **8.3 s** | **18 / 18 (100%)** | **16 / 18 (88.9%§)** | **10 / 12 (83.3%§)** | **$0.62** |
| **`#43`** | **Anthropic `claude-opus-5-5 · medium`** | **NeonDojo `v4 + facts v1.2`** | **1,392 total out** | **14.6 s** | **18 / 18 (100%)** | **15 / 18 (83.3%)** | **10 / 12 (83.3%)** | **$0.77** |
| **`#49`** | **Google `gemini-4-neon`** *(8k cap‡)* | **NeonDojo `v4 + facts v1.2`** | **4,715 / 379** | **47.6 s** | 15 / 18 *(3× empty‡)* | **14 / 18 (77.8%‡)** | **10 / 12 (83.3%‡)** | **$1.51** |
| **`#38`** | **Anthropic `claude-sonnet-5-5 · medium`** | **NeonDojo `v4 + facts v1.2`** | **656 total out** | **6.3 s** | **18 / 18 (100%)** | **14 / 18 (77.8%†)** | **9 / 12 (75.0%†)** | **$0.25** |
| **`#47`** | **Google `gemini-3.1-pro-preview`** | **NeonDojo `v4 + facts v1.2`** | **3,638 / 379** | **24.8 s** | **18 / 18 (100%)** | **14 / 18 (77.8%)** | **9 / 12 (75.0%)** | **$0.97** |
| `#25` | Anthropic `claude-sonnet-5-5 · high` | `structured_points` | ~6,278 total out | 53.5 s | **18 / 18 (100%)** | — *(18/18 human)* | **9 / 12 (75.0%)** | $1.16 |
| **`#40`** | **Anthropic `claude-sonnet-5-5 · high`** | **NeonDojo `v4 + facts v1.2`** | **1,397 total out** | **12.2 s** | **18 / 18 (100%)** | **12 / 18 (66.7%)** | **8 / 12 (66.7%)** | **$0.39** |
| **`#48`** | **Google `gemini-3.8-flash`** | **NeonDojo `v4 + facts v1.2`** | **883 / 353** | **10.9 s** | **18 / 18 (100%)** | **11 / 18 (61.1%)** | **7 / 12 (58.3%)** | **$0.12** |
| **`#39`** | **Anthropic `claude-sonnet-5-5 · low`** | **NeonDojo `v4 + facts v1.2`** | **671 total out** | **6.5 s** | **18 / 18 (100%)** | **9 / 18 (50.0%)** | **7 / 12 (58.3%)** | **$0.26** |
| **`#42`** | **Anthropic `claude-haiku-5-5 · medium`** | **NeonDojo `v4 + facts v1.2`** | **2,124 total out** | **10.8 s** | **18 / 18 (100%)** | **7 / 18 (38.9%)** | **7 / 12 (58.3%)** | **$0.03** |
| **`#50`** | **OpenAI `gpt-5.4-mini · medium`** | **NeonDojo `v4 + facts v1.2`** | **1,893 / 2,232** | **12.5 s** | **18 / 18 (100%)** | **7 / 18 (38.9%)** | **4 / 12 (33.3%)** | **$0.21** |
| **`#53`** | **oMLX `gemma-4-31B-it-MLX-4bit`** *(dense 31B, cap `1536`)* | **NeonDojo `v4 + facts v1.2 + repair1`** | **1,349 / 1,675** | **102 s** (`19.8 tok/s`) | **18 / 18 (100%)** | **6 / 18 (33.3%¶)** | **4 / 12 (33.3%¶)** | **$0.00** |
| **`#41`** | **Anthropic `claude-haiku-5-5 · low`** | **NeonDojo `v4 + facts v1.2`** | **1,529 total out** | **8.3 s** | **18 / 18 (100%)** | **5 / 18 (27.8%)** | **3 / 12 (25.0%)** | **$0.02** |
| **`#37`** | **oMLX `Qwen4-35B-A3B-4bit · low`** *(cap `1536`)* | **NeonDojo `v4 + facts v1.2 + repair1`** | **1,662 / 2,162** | **18.0 s** (`138.6 tok/s`) | **17 / 18 (94.4%)** | **3 / 18 (16.7%)** | **1 / 12 (8.3%)** | **$0.00** |
| **`#54`** | **oMLX `gemma-4-26B-A4B-it-QAT-MLX-4bit`** *(MoE 4B active, cap `1536`)* | **NeonDojo `v4 + facts v1.2 + repair1`** | **1,532 / 1,833** | **36.7 s** (`53.4 tok/s`) | **18 / 18 (100%)** | **3 / 18 (16.7%¶)** | **2 / 12 (16.7%¶)** | **$0.00** |
| `#35` | Anthropic `claude-sonnet-5-5 · medium` | `structured_points` | ~1.36k total out | 13.1 s | 15 / 18 (83.3%) | 3 / 18 (16.7%) | 2 / 12 (16.7%) | $0.27 |
| `#36` | oMLX `Qwen4-35B-A3B-4bit · high` *(cap `6144`)* | NeonDojo `v3 + facts-v1.1` | 5,259 / 5,648 | 36.8 s (`160.5 tok/s`) | 14 / 18 (77.8%) | 1 / 18 (5.6%) | 1 / 12 (8.3%) | **$0.00** |
| `#32` | Anthropic `claude-haiku-5-5 · low` | `structured_points` | — | 20.6 s | 10 / 18 (55.6%) | 1 / 18 (5.6%) | 1 / 12 (8.3%) | $0.04 |
| `#31` | oMLX `Qwen4-35B-A3B-4bit · low` *(cap `1536`)* | NeonDojo `v3 + facts-v1.1` | 1,290 / 1,675 | 15.0 s (`124.8 tok/s`) | 16 / 18 (88.9%) | 0 / 18 (0.0%) | 0 / 12 (0.0%) | **$0.00** |
| `#34` | Anthropic `claude-sonnet-5-5 · low` | `structured_points` | ~1.2k total out | 11.9 s | 17 / 18 (94.4%) | 0 / 18 (0.0%) | 0 / 12 (0.0%) | $0.24 |
| `#33` | Anthropic `claude-haiku-5-5 · high` | `structured_points` | 4,096 (cap) | 21.1 s | 0 / 18 *(18× empty)* | — | — | $0.04 |

*† Judge `#8` initially scored Run #38 at 13/18 because it misread Pos 9 (`12a–12a`, 8-cube) as "any win takes the match". Fixing the judge prompt with deterministic `Cube & Match Stakes` (`NeonJudge-8iu`, `format_cube_stakes`) flipped Pos 9 to `PASS`, confirming Run #38 at **14 / 18 (77.8%)** and **9 / 12 (75.0% `dev+test`)**—matching `claude-sonnet-5-5 · high` at **8.5× lower latency** (`6.3 s` vs `53.5 s`) and **4.6× lower cost** (`$0.25` vs `$1.16`).*
*‡ On Run #49 (`gemini-4-neon`), 3 of 4 Judge FAILs were empty responses caused by exhausting `maxOutputTokens=8192` inside thinking; on non-empty responses, `gemini-4-neon` achieved **14 / 15 (93.3%)** and **6 / 6 (100%) on held-out `test`**. Gemini costs include `thoughtsTokenCount` billed at output rates (`gemini-3.8-flash` reflects its `$0.75 / $3.75` intro rate through Dec 31, 2026).*
*§ On Run #52 (`gpt-6.3-astra · medium`) Pos 15 (`item#72`), Judge #12 miscalculated `194 − 47` as `137` instead of `147`, making `gpt-6.3-astra`'s true pass rate **17 / 18 (94.4%)** (`11 / 12` `dev+test`), tying `gpt-6.2-sol` and `claude-opus-5-5 · high`.*
*¶ Runs #53–#54 (`neonjudge-uxh-01`, NeonDojo `c731daba7`) were scored by **Judge #13**, which uses Judge #12's exact prompt with `Cube & Match Stakes` (`36` judged, `0` errors, `$0.60`). Run #37 (Qwen4) was scored by Judge #7, before that fix; its re-judge with Judge #12's prompt is still pending, and the `Cube & Match Stakes` fix moved Run #38 by one item. Wilson 95% intervals for `n = 18`: `6 / 18` → `[16.3%, 56.3%]`, `3 / 18` → `[5.8%, 39.2%]`.*

This 3-provider sweep cleanly separates the failure mechanisms and quantifies the exact impact of `facts v1.2` across OpenAI, Anthropic, and Google frontier models:

- **Deterministic domain grounding unlocks 94%+ accuracy at 6-second latency and <$0.01/position (`Runs #38–#52`):** Every non-truncated `v4 + facts v1.2` cloud run across all three providers (`216 / 216` traces) achieved **18 / 18 (100%)** deterministic code checks with `0` errors. **`openai/gpt-6.2-sol · medium`** (`Run #51` — NeonDojo's built-in OpenAI preset, `$2 / $10` per 1M) dominated the entire speed–cost–accuracy Pareto frontier at **17 / 18 (94.4%, `11 / 12 = 91.7%` `dev+test`, `6 / 6` `test`)** in **6.3 s** for just **`$0.16` total (`$0.0086`/position)** using only `63` reasoning tokens (`359` total out)—**5.7× cheaper and 2.7× faster** than **`anthropic/claude-opus-5-5 · high`** (`Run #44`: **17 / 18 = 94.4%**, `17.2 s`, `$0.88`), **4× cheaper** than **`openai/gpt-6.3-astra · medium`** (`Run #52`: `16 / 18`, true **17 / 18**, `8.3 s`, `$0.62`), **9.7× cheaper** than **`google/gemini-4-neon`** (`Run #49`: `14 / 15 = 93.3%` non-empty, `47.6 s`, `$1.51`), and even **38% cheaper** than **`claude-sonnet-5-5 · medium`** (`Run #38`: **14 / 18 = 77.8%**, `6.3 s`, `$0.25`). At the ultra-budget tier, **`google/gemini-3.8-flash`** (`Run #48`: **11 / 18 = 61.1%**, `10.9 s`, **`$0.12`**) clearly outperformed `claude-haiku-5-5 · medium` (`7 / 18`, `$0.03`) and `gpt-5.4-mini · medium` (`7 / 18`, `$0.21`).
- **Model-capacity ceiling vs. thinking budget (`Run #36`, Judge #6):** Raising local `Qwen4-35B-A3B-4bit` per-request via oMLX (`reasoning_effort: "high"`, `thinking_budget: 6144`, `max_tokens: 8192`) delivered **4× more thinking tokens** (`1,290 → 5,259`) at `160.5 tok/s`—yet Judge PASS moved only from **0/18 → 1/18 (5.6%)** while latency rose 2.5× (`15.0 s → 36.8 s`).
- **Tactical Deltas (`facts v1.2`) + Local Verify/Self-Repair (`Run #37`, Judge #7) tripled Qwen4's Judge PASS (`0/18 → 1/18 → 3/18`, matching baseline `claude-sonnet-5-5 · medium` at `$0.00`):** At `low` effort (`18.0 s` avg, `138.6 tok/s`), the local deterministic verifier flagged `5/18` initial drafts and repaired **4/5 cleanly** on a single retry, pushing code-check pass rate to a record **17 / 18 (94.4%)** and Judge PASS to **3 / 18 (16.7%)** (passing Pos 2, Pos 6, and Pos 12—explicitly citing exact `opp_bar_entry` odds `20/36`, `27/36` / `9/36` dance, and `11/36` vs `20/36` on Pos 15). Closing the remaining local-model gap from **16.7% → 75–100%** still requires either a **higher-active-parameter local model** or **MLX LoRA distillation** (`backend/scripts/lora_distill.py`).
- **Higher-active-parameter local models (`Runs #53–#54`, Judge #13) passed every code check, but only the dense 31B model moved the Judge:** Both Gemma 4 models ran all 18 items with NeonDojo `v4 + facts v1.2 + repair1` and are the first local runs at **18 / 18 (100%)** deterministic code checks. Dense **`gemma-4-31B-it-MLX-4bit`** (`Run #53`) doubled Qwen4's Judge PASS to **6 / 18 (33.3%)** (`4 / 12` `dev+test`; passing items `58, 60, 68, 69, 71, 72`) with `1` flagged draft repaired cleanly, but at **102 s** per explanation (`19.8 tok/s`, `5.7×` Run #37's latency) it is unusable interactively. The 4B-active MoE **`gemma-4-26B-A4B-it-QAT-MLX-4bit`** (`Run #54`) hit the `1,536`-token thinking cap on every item and matched Qwen4 at **3 / 18 (16.7%)** with `2×` its latency (`36.7 s`). With `n = 18` the intervals overlap heavily, so the 31B gain is a signal consistent with the active-parameter hypothesis rather than a finding; it remains well below `claude-sonnet-5-5 · medium` (`14 / 18`, Wilson `[54.8%, 91.0%]`), whose interval only just overlaps the 31B's upper bound (`56.3%`). A third candidate, `Muse-Glimmer-1.5-30B-MLX-4bit`, produced no result: with oMLX's thinking budget disabled, every request ran to `max_tokens = 4096` (`finish_reason=length`, ~205 s) without a visible answer, and the run was stopped after `4` consecutive errors. A fair rerun needs the same `1,536`-token cap.

### Tier 4 — OpenAI Judge Calibration (`Judges #14–#15`), Gemma 4 Thinking-Budget Sweep (`Runs #55–#62`), and LoRA Distillation Pilot (`NeonJudge-3t7`)

After Anthropic credits were exhausted, we added native OpenAI GPT-5/GPT-6 reasoning-effort support (`PR #57`), calibrated **`openai/gpt-6.2-sol · medium`** as a Binary LLM-as-Judge on Session #6 (**Judge #14**), re-scored the local vs. cloud baselines apples-to-apples (**Judge #15**), and ran a full 8-run **Gemma 4 thinking-budget sweep** (`Runs #55–#62`, `144` local answers, `0` failed code checks, `$0.00` inference + `$0.95` judge, **Judge #16**):

#### 1. Judge Calibration & Cross-Judge Sensitivity (`Judges #3, #13, #14, #15`)

| Judge Run | Judge Model & Effort | Session #6 TPR (Error Recall) | Session #6 TNR (Pass Specificity) | Cost | Key Takeaway |
| :-: | :--- | :---: | :---: | :---: | :--- |
| `#3` | `anthropic/claude-sonnet-5-5` | **100.0% (24/24)** | **75.0% (9/12)** | $0.63 | Strictest factual bar; scored `gemma-4-31B` Run #53 at **6 / 18 (33.3%)** (`Judge #13`). |
| `#14` | `openai/gpt-6.2-sol · medium` | **95.8% (23/24)** | **50.0% (6/12)** | $0.25 | Caught 5 genuine factual errors in Sonnet's Session #6 traces, but also rejects ~half of human-PASS answers; scored the *exact same* Run #53 at **12 / 18 (66.7%)** (`Judge #15`). |
| `#15` *(calib)* | `openai/gpt-6.2-sol · high` | 95.8% (23/24) | 41.7% (5/12) | $0.34 | Stricter on passes without higher error recall. |

!!! warning "Never compare pass rates across different judges"
    Evaluating the **identical** `gemma-4-31B` Run `#53` outputs yielded **6 / 18 (33.3%)** under Claude Sonnet (`Judge #13`) versus **12 / 18 (66.7%)** under OpenAI `gpt-6.2-sol · medium` (`Judge #15`). Under the same OpenAI rubric (`Judge #15`), apples-to-apples scores were: `Qwen4` Run `#37` **2 / 18**, `gemma-4-26B-A4B` Run `#54` **9 / 18**, `gemma-4-31B` Run `#53` **12 / 18**, and `gpt-6.2-sol · medium` Run `#51` **17 / 18**. Because Session #6's 36 calibration rows come from only 12 positions (all human PASS from Sonnet, all human FAIL from Qwen4), fresh **blinded human verification** across mixed local and cloud outputs (Session `#19`, `NeonJudge-4ag`) remains essential before declaring any model production-ready.

#### 2. Gemma 4 Thinking-Budget Sweep (`Runs #55–#62`, OpenAI Judge #16)

All 144 final local outputs passed **6 / 6 (100%)** deterministic code checks (`2` invalid initial drafts on `26B` were repaired cleanly on retry):

| Run | Model (Local oMLX, `$0.00`) | Thinking Budget | Code Checks | OpenAI Judge #16 PASS | Avg Latency |
| :-: | :--- | :---: | :---: | :---: | :---: |
| `#55` | `gemma-4-26B-A4B` (MoE, 4B active) | `0` | 18 / 18 | 2 / 18 (11.1%) | 10.1 s |
| `#56` | `gemma-4-26B-A4B` (MoE, 4B active) | `256` | 18 / 18 | 1 / 18 (5.6%) | 12.1 s |
| `#57` | `gemma-4-26B-A4B` (MoE, 4B active) | `512` | 18 / 18 | 4 / 18 (22.2%) | 15.6 s |
| `#58` | `gemma-4-26B-A4B` (MoE, 4B active) | `1,536` | 18 / 18 | 8 / 18 (44.4%) | 32.9 s |
| **`#59`** | **`gemma-4-31B` (dense 31B)** | **`0`** | **18 / 18** | **13 / 18 (72.2%)** | **34.6 s** |
| **`#60`** | **`gemma-4-31B` (dense 31B)** | **`256`** | **18 / 18** | **14 / 18 (77.8%)** | **43.4 s** |
| `#61` | `gemma-4-31B` (dense 31B) | `512` | 18 / 18 | 12 / 18 (66.7%) | 40.8 s |
| **`#62`** | **`gemma-4-31B` (dense 31B)** | **`1,536`** | **18 / 18** | **16 / 18 (88.9%)** | **79.4 s** |
| `#51` | *Cloud reference: `gpt-6.2-sol · medium`* | *Cloud* | *18 / 18* | *17 / 18 (94.4%)* | *6.3 s* |

Key findings from the sweep:

- **Dense `gemma-4-31B` works surprisingly well with thinking disabled (`budget=0`):** At `34.6 s`, `31B · budget=0` (`13 / 18`) decisively beat `26B-A4B` even at its full `1,536`-token budget (`8 / 18`, `32.9 s`), making **`gemma-4-31B · budget=0`** the clear base model and latency target for LoRA distillation.
- **Persistent spatial/causal blind spot (`Position #61`):** Every one of the 8 Gemma variants failed Benchmark #5 Position `#61`, claiming that making the 9-point blocks the opponent from entering from the bar—even though the 9-point is outside the `1–6` home board and both candidate plays leave the exact same entry points covered. Eliminating such board-geometry and causal errors without paying the `1,536`-token thinking latency penalty is the primary target of LoRA fine-tuning.

#### 3. Leak-Free MLX LoRA Distillation Pilot (`NeonJudge-3t7`)

Four concrete engineering lessons shaped the first real Apple Silicon MLX LoRA pilot for `gemma-4-31B`:

1. **Sequence-length truncation guard (`PR #58`, `NeonJudge-3t7.1`):** Auditing all 54 real Benchmark #5 traces with the actual local Gemma 4 31B tokenizer revealed prompt lengths of **2,590–2,956 tokens** and full chat lengths of **2,876–3,285 tokens**. With the original `max_seq_length: 2560` and `mask_prompt: true`, **54 / 54 examples would have truncated the entire teacher answer**. `backend/scripts/lora_distill.py format` now defaults to `max_seq_length: 4096`, requires `--model` to tokenize every train/valid chat with the target MLX chat template, verifies exact generation-vs-training prompt-mask prefix parity (preventing empty thought channels from masking answer tokens at `budget=0`), and fails fast if any reply would be cut off.
2. **Whole-match holdout & cross-suite screening (`NeonJudge-3t7.2`, `3t7.3`):** Excluding entire Benchmark #5 source matches (`8 / 9` `sample_data/` matches) and screening all roots plus all legal successors in both orientations against cross-suite archives (`private.bin`, `roots.bin`, `blocked.bin`) reduced `sample_data/` from 217 raw blunders to **0 eligible training examples**. Sourcing **25 fresh independent 11-point BMAB tournament matches** (New York Metro Open 2025 Players Cup, 34 distinct players, analyzed at XG 3-ply/World Class + XG Roller+) yielded **619** leak-free positions across a fixed **22-train / 3-valid match split** (`0` protected board overlaps).
3. **High-yield teacher distillation (`gpt-6.2-sol · medium`):** Generating all 619 teacher explanations produced `0` API errors, **618 / 619 (99.8%)** code-check PASS, **598 / 619 (96.6%)** calibrated OpenAI Judge PASS, and **597 (96.4%)** LoRA-ready examples (`508 train` + `89 valid`, max sequence **3,414 / 4,096 tokens**) for **`$9.62`** total (`$5.22` teacher + `$4.39` judge).
4. **Matched `VLM MTP` baseline caveat for oMLX LoRA evaluation:** On Apple Silicon M4 Pro (64 GB RAM), QLoRA trains `32.7M` parameters (`0.106%` of `gemma-4-31B`, `26.4 GB` peak memory, `400` iters / `100` optimizer steps; initial fixed-10-example val loss `2.854`, run in progress). Because oMLX cannot keep **`VLM MTP`** acceleration enabled while serving a LoRA adapter—whereas `Run #59` had `VLM MTP` active—fair post-training evaluation requires an additional matched base-model run with `VLM MTP` disabled alongside the adapted run.

---

## 6. Roadmap for Closing the Local-Model Gap

The evidence from Sessions `#4–#19` cleanly maps the remaining work across local coaching, evaluator rigor, and full-match scope:

1. **Complete & Verify First `gemma-4-31B` LoRA Pilot (`NeonJudge-3t7`, In Progress):** Evaluate the trained `budget=0` adapter on Benchmark #5 against both the matched `VLM MTP`-off base model and the `budget=1536` baseline, targeting `budget=1536` coaching quality at `budget=0` latency—followed by a **blinded human review** (`NeonJudge-4ag`, Session `#19`) so conclusions do not rest solely on a 50%-TNR automated judge.
2. **Expand Blinded Judge Calibration (`NeonJudge-4ag`):** Build a balanced second blinded calibration set containing passing and failing responses from **Gemma 4, Qwen4, and OpenAI** on fresh positions so automated judge TPR/TNR is measured within-model rather than conflating model style with correctness.
3. **Full Match-Assessment Benchmark (`NeonJudge-5up`):** Benchmark #5 and the current LoRA pilot evaluate **single-position checkerplay explanations** (`position_explainer.rs`). NeonDojo's full **Match Assessment** pipeline (`match_assessment/`, synthesizing up to 24 decisions, checkerplay vs. cube prioritization, recurring thematic weaknesses, and personalized drills) requires its own 20–30 match benchmark with deterministic citation/equity-loss verification and structured-report checks before declaring a local fine-tuned model ready for end-to-end coaching.

!!! tip "Keep engine-grounding non-negotiable"
    Run #30 (`choose_move`: **50% illegal moves, 11.1% best**) confirmed that NeonDojo's separation of responsibilities—**NeonGammon / PureTD** for move equities, **Rust** for `[CANONICAL_FACTS]`, and the **LLM** strictly for coaching explanation—remains the right architecture. See the [ML Engineer Guide](ml-engineer-guide.md) for the exact export/import and MLX LoRA workflows and [Providers, oMLX & Prompts](providers.md) for oMLX and OpenAI configuration details.
