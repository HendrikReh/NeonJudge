#!/usr/bin/env python3
"""CLI for MLX LoRA candidate auditing, extraction and trace formatting.

Usage:
  1) Audit match provenance before extracting from an independently split corpus:
     python backend/scripts/lora_distill.py audit \
       --xg-dir sample_data --out backend/data/lora_pilot/manifest.json
     python backend/scripts/lora_distill.py extract \
       --xg-dir /path/to/independent/train \
       --out /tmp/lora_distill_inputs.json

  2) Generate teacher traces via NeonDojo's exact production prompt pipeline:
     cargo run --locked -p neondojo --bin neonjudge_eval -- \
       --inputs /tmp/lora_distill_inputs.json \
       --prompt-mode engine_grounded \
       --out /tmp/lora_teacher_traces.json

  3) Filter through holdout + 100%-TNR code checks (+ optional judge pass IDs)
     and emit `train.jsonl`, `valid.jsonl`, and `mlx_lora_config.yaml`:
     python backend/scripts/lora_distill.py format \
       --model "/path/to/gemma-4-31B-it-MLX-4bit" \
       --manifest /tmp/lora_distill_inputs.json \
       --traces /tmp/lora_teacher_traces.json \
       --out-dir backend/data/lora_distill
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.evals.lora_distill import (  # noqa: E402
    DEFAULT_MAX_SEQ_LENGTH,
    ChatProcessor,
    extract_distill_manifest,
    filter_and_format_mlx_lora,
    load_holdout_signatures,
    render_mlx_lora_config,
    validate_mlx_sequences,
)
from app.evals.lora_pilot import prepare_pilot  # noqa: E402
from app.evals.gemma_direct import direct_model  # noqa: E402

DEFAULT_BENCHMARKS = [
    ROOT / "sample_data" / "stratified_xg_blunders_v2.json",
    ROOT / "sample_data" / "stratified_checkerplay_benchmark.json",
]


def cmd_audit(args: argparse.Namespace) -> int:
    result = prepare_pilot(
        sorted(Path(args.xg_dir).rglob("*.xg")),
        DEFAULT_BENCHMARKS,
        min_blunder=args.min_blunder,
    )
    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["audit"], indent=2))
    print(f"Review only: {result['item_count']} candidates. No training split exported.")
    return 0


def cmd_extract(args: argparse.Namespace) -> int:
    bench_paths = [Path(p) for p in (args.holdout_benchmark or DEFAULT_BENCHMARKS) if Path(p).exists()]
    holdout_xgids, holdout_boards = load_holdout_signatures(bench_paths)
    xg_dir = Path(args.xg_dir)
    match_paths = sorted(p for p in xg_dir.rglob("*") if p.is_file())
    manifest = extract_distill_manifest(
        match_paths,
        holdout_xgids,
        holdout_boards,
        min_blunder=args.min_blunder,
        max_items=args.max_items,
    )
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(
        f"Extracted {manifest['item_count']} leak-free position(s) "
        f"(skipped {manifest['skipped_holdout']} holdout overlap(s)) -> {out_path}"
    )
    return 0


def check_chat_prefix(process: ChatProcessor, tokenizer) -> ChatProcessor:
    """A generation-only prefix can silently mask the first answer tokens."""
    def checked(record):
        tokens, offset = process(record)
        prefix = tokenizer.apply_chat_template(
            record["messages"][:-1], tools=record.get("tools"), add_generation_prompt=True,
            return_dict=False,
        )
        if tokens[:offset] != prefix:
            raise ValueError("MLX prompt mask does not match the chat prefix. Check the tokenizer template.")
        return tokens, offset

    return checked


def load_mlx_chat_processor(model: Path, *, original: Path | None = None) -> ChatProcessor:
    """Use the trainer's chat template and mask logic without loading model weights."""
    if not model.is_dir():
        raise ValueError(f"--model must point to a local MLX model directory: {model}")
    try:
        from mlx_lm.tuner.datasets import ChatDataset
        from mlx_lm.utils import load_tokenizer
    except ImportError as exc:
        raise ValueError(f"Run format in the MLX-LM training environment: {exc}") from exc

    tokenizer = load_tokenizer(model, tokenizer_config_extra={"local_files_only": True})
    process = check_chat_prefix(ChatDataset([], tokenizer, mask_prompt=True).process, tokenizer)
    if original is None:
        return process
    stock = load_tokenizer(original, tokenizer_config_extra={"local_files_only": True})

    def checked(record):
        tokens, offset = process(record)
        messages = record["messages"]
        prefix = stock.apply_chat_template(
            messages[:-1], enable_thinking=False, add_generation_prompt=True, return_dict=False
        )
        answer = messages[-1]["content"]
        if tokens[:offset] != prefix or not answer or not stock.decode(tokens[offset:]).startswith(answer):
            raise ValueError("Direct Gemma prompt or supervised answer differs from generation")
        return tokens, offset

    return checked


def cmd_format(args: argparse.Namespace) -> int:
    bench_paths = [Path(p) for p in (args.holdout_benchmark or DEFAULT_BENCHMARKS) if Path(p).exists()]
    holdout_xgids, holdout_boards = load_holdout_signatures(bench_paths)
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    traces = json.loads(Path(args.traces).read_text(encoding="utf-8"))
    judge_ids = None
    if args.judge_pass_ids:
        raw = json.loads(Path(args.judge_pass_ids).read_text(encoding="utf-8"))
        judge_ids = {int(x) for x in raw}

    result = filter_and_format_mlx_lora(
        manifest,
        traces,
        holdout_xgids,
        holdout_boards,
        judge_pass_item_ids=judge_ids,
        min_words=args.min_words,
        max_words=args.max_words,
        valid_ratio=args.valid_ratio,
    )
    if not result["train"]:
        raise ValueError("No training examples remain after filtering")
    model = args.model.expanduser().resolve()
    out_dir = Path(args.out_dir)
    if manifest.get("match_splits") and not result["valid"]:
        raise ValueError("No frozen validation examples remain")
    if args.gemma_direct:
        original = model
        model = direct_model(original, out_dir / "gemma-direct")
        process = load_mlx_chat_processor(model, original=original)
    else:
        process = load_mlx_chat_processor(model)
    result["stats"]["tokens"] = validate_mlx_sequences(result, process, args.max_seq_length)
    out_dir.mkdir(parents=True, exist_ok=True)
    for split_name in ("train", "valid"):
        path = out_dir / f"{split_name}.jsonl"
        lines = [json.dumps(rec, ensure_ascii=False) for rec in result[split_name]]
        path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    cfg_path = out_dir / "mlx_lora_config.yaml"
    cfg_path.write_text(
        render_mlx_lora_config(
            model_path=str(model),
            data_dir=str(out_dir),
            adapter_path=str(out_dir / "adapters"),
            max_seq_length=args.max_seq_length,
        ),
        encoding="utf-8",
    )
    print(f"Stats: {json.dumps(result['stats'])}")
    print(f"Wrote {len(result['train'])} train, {len(result['valid'])} valid, and {cfg_path}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="MLX LoRA distillation pipeline for NeonJudge.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    audit = sub.add_parser("audit", help="Audit match and successor overlap offline before teacher generation.")
    audit.add_argument("--xg-dir", required=True, help="Include the original XG files for all holdout matches.")
    audit.add_argument("--out", required=True)
    audit.add_argument("--min-blunder", type=float, default=0.030)
    audit.set_defaults(func=cmd_audit)

    p_ext = sub.add_parser("extract", help="Export positions from matches already separated by source.")
    p_ext.add_argument("--xg-dir", required=True, help="Directory containing .xg/.sgf/.mat/.bgf match files.")
    p_ext.add_argument("--out", required=True, help="Output manifest JSON path.")
    p_ext.add_argument("--min-blunder", type=float, default=0.030)
    p_ext.add_argument("--max-items", type=int, default=None)
    p_ext.add_argument("--holdout-benchmark", action="append", default=None)
    p_ext.set_defaults(func=cmd_extract)

    p_fmt = sub.add_parser("format", help="Filter teacher traces and emit MLX LoRA train/valid JSONL.")
    p_fmt.add_argument("--manifest", required=True)
    p_fmt.add_argument("--traces", required=True)
    p_fmt.add_argument("--out-dir", required=True)
    p_fmt.add_argument("--judge-pass-ids", default=None, help="Optional JSON array of judge-passing benchmark_item_ids.")
    p_fmt.add_argument("--model", required=True, type=Path, help="Local MLX model directory including tokenizer.")
    p_fmt.add_argument("--gemma-direct", action="store_true", help="Use the same budget-zero Gemma 4 template for validation and MLX training.")
    p_fmt.add_argument(
        "--max-seq-length", type=int, default=DEFAULT_MAX_SEQ_LENGTH,
        help="Full templated token limit for preflight and MLX training (default: %(default)s).",
    )
    p_fmt.add_argument("--min-words", type=int, default=80)
    p_fmt.add_argument("--max-words", type=int, default=380)
    p_fmt.add_argument("--valid-ratio", type=float, default=0.1)
    p_fmt.add_argument("--holdout-benchmark", action="append", default=None)
    p_fmt.set_defaults(func=cmd_format)

    args = ap.parse_args()
    try:
        return args.func(args)
    except (ValueError, OSError) as exc:
        ap.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
