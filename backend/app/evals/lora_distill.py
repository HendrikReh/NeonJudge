"""Leak-free dataset extraction, verification filtering, and MLX LoRA formatting
for distilling engine-grounded Grandmaster checkerplay explanations into local
Apple Silicon models (e.g. `gemma-4-31B-it-MLX-4bit`).

Guarantees:
1. Strict holdout isolation: every `dev` and `test` XGID AND every board-layout
   signature (first colon-delimited XGID field) from configured benchmark JSONs
   is excluded from candidate extraction and LoRA JSONL output.
2. Zero train/serving prompt skew: emits NeonJudge `export-inputs` `schema_version: "1.0"`
   manifests so NeonDojo's `neonjudge_eval` renders exact production prompts
   (`[NEONDOJO_CANONICAL_GROUNDING]` + `[CANONICAL_FACTS]` + `[ENGINE_EVALUATION]`).
3. Double verification gate: every training example MUST pass all deterministic
   `run_code_checks` assertions and, when provided, the calibrated
   Binary LLM-as-Judge PASS verdict.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Sequence
from pathlib import Path

from ..engine.xgid import canonical_xgid, decode_xgid
from ..parsers import SUPPORTED_EXTENSIONS, parse_match_file
from .code_checks import run_code_checks

DEFAULT_MAX_SEQ_LENGTH = 4096
GRAD_ACCUMULATION_STEPS = 4
ChatProcessor = Callable[[dict], tuple[Sequence[int], int]]

_SYSTEM_USER_RE = re.compile(
    r"^===\s*SYSTEM[^\n]*===\n(?P<system>.*?)\n\n===\s*USER\s*===\n(?P<user>.*)$",
    re.DOTALL,
)


def canonical_xgid_and_board_key(xgid: str) -> tuple[str, str]:
    """Return `(canonical_xgid, board_only_key)` after normalizing turn-on-roll orientation."""
    canon = canonical_xgid(xgid)
    board_key = canon.split(":", 1)[0]
    return canon, board_key


def load_holdout_signatures(
    benchmark_json_paths: Sequence[Path],
    holdout_splits: set[str] = frozenset({"dev", "test"}),
) -> tuple[set[str], set[str]]:
    """Load `(holdout_xgids, holdout_board_keys)` from benchmark JSON files."""
    xgids: set[str] = set()
    board_keys: set[str] = set()
    for path in benchmark_json_paths:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        for item in data.get("items", []):
            split = str(item.get("split", item.get("dataset_split", ""))).strip().lower()
            if split not in holdout_splits:
                continue
            raw_xgid = item.get("xgid")
            if not raw_xgid:
                continue
            canon, bkey = canonical_xgid_and_board_key(raw_xgid)
            xgids.add(raw_xgid)
            xgids.add(canon)
            board_keys.add(bkey)
    return xgids, board_keys


def is_holdout_position(
    xgid: str,
    holdout_xgids: set[str],
    holdout_board_keys: set[str],
) -> bool:
    """Return True if `xgid` matches any held-out XGID or identical board arrangement."""
    if xgid in holdout_xgids:
        return True
    try:
        canon, bkey = canonical_xgid_and_board_key(xgid)
    except Exception:
        return True
    return canon in holdout_xgids or bkey in holdout_board_keys


def extract_distill_manifest(
    match_paths: Sequence[Path],
    holdout_xgids: set[str],
    holdout_board_keys: set[str],
    *,
    min_blunder: float = 0.030,
    max_items: int | None = None,
    benchmark_id: int = 9001,
    benchmark_name: str = "NeonJudge LoRA Distillation Corpus",
) -> dict:
    """Parse real `.xg`/`.sgf`/`.mat`/`.bgf` matches into a leak-free `export-inputs` manifest."""
    items: list[dict] = []
    seen_xgids: set[str] = set()
    skipped_holdout = 0
    next_id = 1

    for path in sorted(match_paths):
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        parsed = parse_match_file(path.read_bytes(), path.name)
        for pos in parsed.positions:
            if not pos.candidates or len(pos.candidates) < 2:
                continue
            loss = float(pos.equity_loss or 0.0)
            if loss < min_blunder:
                continue
            if is_holdout_position(pos.xgid, holdout_xgids, holdout_board_keys):
                skipped_holdout += 1
                continue
            canon, _ = canonical_xgid_and_board_key(pos.xgid)
            if canon in seen_xgids:
                continue
            seen_xgids.add(canon)

            best_move = pos.best_move or pos.candidates[0].move
            contrast_move = pos.recorded_move
            if not contrast_move or contrast_move == best_move:
                contrast_move = pos.candidates[1].move
            framing = "contrast" if contrast_move and contrast_move != best_move else "single_best"

            cands_payload = []
            # NeonDojo renders at most five rows. Keep the played move's original
            # rank and equity even if it falls below the top five.
            displayed = list(enumerate(pos.candidates[:5], start=1))
            for rank, c in enumerate(pos.candidates[5:], start=6):
                if c.move == contrast_move:
                    displayed[-1] = (rank, c)
                    break
            for rank, c in displayed:
                cands_payload.append(
                    {
                        "rank": rank,
                        "move": c.move,
                        "equity": c.equity,
                        "diff": c.diff,
                        "win_pct": c.win_pct,
                        "gammon_pct": c.gammon_pct,
                        "bg_pct": c.bg_pct,
                    }
                )

            items.append(
                {
                    "benchmark_item_id": next_id,
                    "dataset_split": "train",
                    "framing_mode": framing,
                    "xgid": canon,
                    "dice": [int(pos.dice[0]), int(pos.dice[1])],
                    "match_length": int(pos.match_length),
                    "away_player": int(pos.away_player),
                    "away_opp": int(pos.away_opp),
                    "crawford": bool(pos.crawford),
                    "cube_value": int(pos.cube_value),
                    "cube_owner": int(pos.cube_owner),
                    "target_move": best_move,
                    "contrast_move": contrast_move if framing == "contrast" else None,
                    "recorded_move": pos.recorded_move,
                    "best_move": best_move,
                    "equity_loss": round(loss, 4),
                    "source_match": path.name,
                    "board": {"points": list(pos.board.points)},
                    "candidates": cands_payload,
                }
            )
            next_id += 1
            if max_items is not None and len(items) >= max_items:
                break
        if max_items is not None and len(items) >= max_items:
            break

    return {
        "schema_version": "1.0",
        "benchmark_id": benchmark_id,
        "benchmark_name": benchmark_name,
        "description": (
            f"Checkerplay distillation manifest extracted with min_blunder={min_blunder:.3f} "
            f"(skipped_holdout={skipped_holdout})."
        ),
        "item_count": len(items),
        "skipped_holdout": skipped_holdout,
        "items": items,
    }


def split_rendered_prompt(rendered_prompt_text: str) -> tuple[str, str]:
    """Split NeonDojo's `=== SYSTEM ... === / === USER ===` transcript into `(system, user)`."""
    m = _SYSTEM_USER_RE.match(rendered_prompt_text.strip())
    if m:
        return m.group("system").strip(), m.group("user").strip()
    return (
        "You are a Grandmaster Backgammon analyst. Ground every claim strictly in [CANONICAL_FACTS].",
        rendered_prompt_text.strip(),
    )


def filter_and_format_mlx_lora(
    manifest: dict,
    traces_payload: dict,
    holdout_xgids: set[str],
    holdout_board_keys: set[str],
    *,
    judge_pass_item_ids: set[int] | None = None,
    min_words: int = 80,
    max_words: int = 380,
    valid_ratio: float = 0.1,
) -> dict:
    """Filter teacher traces through holdout, code-check, and optional judge gates into MLX chat JSONL."""
    if manifest.get("audit_only"):
        raise ValueError("A candidate audit is not a frozen training split")
    items_by_id = {int(it["benchmark_item_id"]): it for it in manifest.get("items", [])}
    kept: list[tuple[str, dict]] = []
    stats = {
        "total_traces": 0,
        "kept": 0,
        "rejected_error": 0,
        "rejected_holdout": 0,
        "rejected_unmatched": 0,
        "rejected_code_checks": 0,
        "rejected_judge": 0,
        "rejected_length": 0,
    }

    for tr in traces_payload.get("traces", []):
        stats["total_traces"] += 1
        if tr.get("error_message") or not (tr.get("response_text") or "").strip():
            stats["rejected_error"] += 1
            continue

        item_id = tr.get("benchmark_item_id")
        item = items_by_id.get(int(item_id)) if item_id is not None else None
        if item is None:
            stats["rejected_unmatched"] += 1
            continue

        xgid = tr.get("xgid") or item.get("xgid", "")
        if is_holdout_position(xgid, holdout_xgids, holdout_board_keys):
            stats["rejected_holdout"] += 1
            continue

        if judge_pass_item_ids is not None and int(item["benchmark_item_id"]) not in judge_pass_item_ids:
            stats["rejected_judge"] += 1
            continue

        resp_text = str(tr["response_text"]).strip()
        words = len(resp_text.split())
        if words < min_words or words > max_words:
            stats["rejected_length"] += 1
            continue

        dec = decode_xgid(xgid)
        code_res = run_code_checks(
            board=dec.board,
            dice=dec.dice,
            target_move=item.get("target_move") or item.get("best_move"),
            response_text=resp_text,
            contrast_move=item.get("contrast_move"),
        )
        if not code_res["passed"]:
            stats["rejected_code_checks"] += 1
            continue

        sys_prompt, user_prompt = split_rendered_prompt(tr.get("rendered_prompt_text", ""))
        record = {
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_prompt},
                {"role": "assistant", "content": resp_text},
            ]
        }
        sort_key = hashlib.sha256(f"{xgid}:{tr.get('sample_index', 0)}".encode()).hexdigest()
        kept.append((sort_key, record))

    kept.sort(key=lambda pair: pair[0])
    stats["kept"] = len(kept)

    if len(kept) >= 2 and valid_ratio > 0:
        n_valid = max(1, int(round(len(kept) * valid_ratio)))
    else:
        n_valid = 0
    valid_records = [rec for _, rec in kept[:n_valid]]
    train_records = [rec for _, rec in kept[n_valid:]]
    return {
        "train": train_records,
        "valid": valid_records,
        "stats": stats,
    }


def validate_mlx_sequences(dataset: dict, process: ChatProcessor, max_seq_length: int) -> dict:
    """Measure MLX chat tokens and the mask offset before the trainer truncates a batch."""
    if max_seq_length <= 0:
        raise ValueError("--max-seq-length must be positive")

    stats = {}
    oversized = longest = 0
    for split in ("train", "valid"):
        max_prompt = max_total = 0
        for line, record in enumerate(dataset[split], 1):
            tokens, offset = process(record)
            if not 0 < offset < len(tokens):
                raise ValueError(
                    f"{split}.jsonl line {line}: invalid prompt mask or no supervised tokens "
                    f"(prompt={offset}, total={len(tokens)})"
                )
            max_prompt = max(max_prompt, offset)
            max_total = max(max_total, len(tokens))
            if len(tokens) > max_seq_length:
                oversized += 1
                if len(tokens) > longest:
                    longest = len(tokens)
                    location = f"{split}.jsonl line {line} (prompt={offset}, total={longest})"
        stats[split] = {"max_prompt_tokens": max_prompt, "max_total_tokens": max_total}
    if oversized:
        raise ValueError(
            f"{oversized} example(s) exceed --max-seq-length {max_seq_length}. "
            f"Longest: {location}. Shorten the inputs or set --max-seq-length to at least {longest}."
        )
    return stats


def render_mlx_lora_config(
    *,
    model_path: str = "Qwen4-35B-A3B-4bit",
    data_dir: str = "data/lora_distill",
    adapter_path: str = "adapters/qwen4_checkerplay_v1",
    iters: int = 400,
    max_seq_length: int = DEFAULT_MAX_SEQ_LENGTH,
) -> str:
    """Render a conservative MLX LoRA YAML config sized for a 64 GB Apple Silicon Mac.

    MLX's Adam skips bias correction by default, which makes the first 100 updates 3-6x
    larger than ``learning_rate``. Correcting this delayed the first Gemma pilot's early
    collapse into gibberish but did not prevent it. Schedules count optimizer updates, not
    iterations.
    """
    updates = max(iters // GRAD_ACCUMULATION_STEPS, 1)
    warmup = max(updates // 10, 1)
    return (
        f"# MLX LoRA Distillation Config for NeonDojo Checkerplay Coaching\n"
        f"# Target hardware: 64 GB Apple Silicon (Mac mini M4 Pro)\n"
        f"model: {json.dumps(model_path)}\n"
        f"train: true\n"
        f"fine_tune_type: lora\n"
        f"data: {json.dumps(data_dir)}\n"
        f"adapter_path: {json.dumps(adapter_path)}\n"
        f"batch_size: 1\n"
        f"grad_accumulation_steps: {GRAD_ACCUMULATION_STEPS}\n"
        f"grad_checkpoint: true\n"
        f"iters: {iters}\n"
        f"val_batches: 10\n"
        f"learning_rate: 1.0e-5\n"
        f"optimizer: adam\n"
        f"optimizer_config:\n"
        f"  adam:\n"
        f"    bias_correction: true\n"
        f"lr_schedule:\n"
        f"  name: cosine_decay\n"
        f"  warmup: {warmup}\n"
        f"  warmup_init: 1.0e-6\n"
        f"  arguments: [1.0e-5, {max(updates - warmup, 1)}, 1.0e-6]\n"
        f"steps_per_report: 10\n"
        f"steps_per_eval: 50\n"
        f"save_every: 20\n"
        f"max_seq_length: {max_seq_length}\n"
        f"mask_prompt: true\n"
        f"num_layers: 16\n"
        f"lora_parameters:\n"
        f"  rank: 16\n"
        f"  scale: 32.0\n"
        f"  dropout: 0.05\n"
    )
