"""Tests for leak-free MLX LoRA distillation extraction and trace filtering."""

import json
import sys
from pathlib import Path

import pytest

from scripts import lora_distill as cli

from app.evals.lora_distill import (
    canonical_xgid_and_board_key,
    extract_distill_manifest,
    filter_and_format_mlx_lora,
    is_holdout_position,
    load_holdout_signatures,
    render_mlx_lora_config,
    split_rendered_prompt,
    validate_mlx_sequences,
)
from app.evals.lora_pilot import board_family, prepare_pilot
from app.engine.board import BoardState
from app.engine.moves import generate_legal_moves

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIR = REPO_ROOT / "sample_data"
BM5_JSON = SAMPLE_DIR / "stratified_xg_blunders_v2.json"


def test_extract_distill_manifest_excludes_all_bm5_dev_and_test_positions():
    holdout_xgids, holdout_boards = load_holdout_signatures([BM5_JSON])
    assert len(holdout_xgids) >= 12  # 6 dev + 6 test
    assert len(holdout_boards) >= 12

    xg_files = sorted(SAMPLE_DIR.glob("*.xg"))
    assert len(xg_files) == 9
    manifest = extract_distill_manifest(
        xg_files,
        holdout_xgids,
        holdout_boards,
        min_blunder=0.050,
    )
    assert manifest["schema_version"] == "1.0"
    assert manifest["item_count"] >= 100
    assert manifest["skipped_holdout"] >= 12

    for item in manifest["items"]:
        assert not is_holdout_position(item["xgid"], holdout_xgids, holdout_boards)
        _, bkey = canonical_xgid_and_board_key(item["xgid"])
        assert bkey not in holdout_boards


def test_filter_and_format_mlx_lora_enforces_holdout_code_checks_and_judge_gate():
    holdout_xgids, holdout_boards = load_holdout_signatures([BM5_JSON])
    # Use a real train-only XG position (opening 3-1) plus one dev holdout position.
    dev_xgid = next(iter(holdout_xgids))
    train_xgid = "XGID=-b----E-C---eE---c-e----B-:0:0:1:31:0:0:0:7:10"
    manifest = {
        "schema_version": "1.0",
        "items": [
            {
                "benchmark_item_id": 1,
                "xgid": train_xgid,
                "target_move": "8/5 6/5",
                "contrast_move": "13/10 24/23",
            },
            {
                "benchmark_item_id": 2,
                "xgid": dev_xgid,
                "target_move": "19/16 7/6",
                "contrast_move": "7/4 4/3",
            },
            {
                "benchmark_item_id": 3,
                "xgid": train_xgid,
                "target_move": "8/5 6/5",
                "contrast_move": "13/10 24/23",
            },
        ],
    }
    good_prose = (
        "Playing 8/5 6/5 is clearly superior to 13/10 24/23 on the opening 3-1 roll. "
        "Making your golden 5-point immediately strengthens your home board, starts building a "
        "blocking structure against the opponent's back checkers on the 1-point, and leaves zero "
        "blots exposed to return shots. By contrast, 13/10 24/23 leaves loose blots and gives up "
        "the chance to secure the single most valuable point on the entire board. Both sides start "
        "tied at 167 pips, and after 8/5 6/5 you stand at 163 pips, four pips ahead in the race "
        "with a dominant inner-board anchor point in hand for attacking or priming games ahead."
    )
    bad_prose = (
        "Play 8/5 6/5 rather than 13/10 24/23. You should also consider the illegal move 19/16 "
        "from an empty point while keeping your 199 pips intact across the opening exchange "
        "even though nobody owns that checker on the opening board arrangement at all here "
        "with plenty of extra words to clear the minimum word length threshold easily for this test."
    )
    rendered = "=== SYSTEM (base-v1, facts v1.2) ===\nBase grounding.\n\n=== USER ===\n[CANONICAL_FACTS v1.2]\nExplain."
    traces_payload = {
        "traces": [
            {
                "benchmark_item_id": 1,
                "xgid": train_xgid,
                "sample_index": 0,
                "rendered_prompt_text": rendered,
                "response_text": good_prose,
                "error_message": None,
            },
            {
                "benchmark_item_id": 2,
                "xgid": dev_xgid,
                "sample_index": 0,
                "rendered_prompt_text": rendered,
                "response_text": good_prose,
                "error_message": None,
            },
            {
                "benchmark_item_id": 3,
                "xgid": train_xgid,
                "sample_index": 0,
                "rendered_prompt_text": rendered,
                "response_text": bad_prose,
                "error_message": None,
            },
        ]
    }
    out = filter_and_format_mlx_lora(
        manifest,
        traces_payload,
        holdout_xgids,
        holdout_boards,
        judge_pass_item_ids={1, 2, 3},
        min_words=40,
    )
    assert out["stats"]["kept"] == 1
    assert out["stats"]["rejected_holdout"] == 1
    assert out["stats"]["rejected_code_checks"] == 1
    rec = out["train"][0]
    assert [m["role"] for m in rec["messages"]] == ["system", "user", "assistant"]
    assert rec["messages"][0]["content"] == "Base grounding."
    assert rec["messages"][1]["content"].startswith("[CANONICAL_FACTS v1.2]")

    sys_p, usr_p = split_rendered_prompt(rendered)
    assert sys_p == "Base grounding." and usr_p.startswith("[CANONICAL_FACTS v1.2]")
    cfg = render_mlx_lora_config()
    assert "mask_prompt: true" in cfg and "fine_tune_type: lora" in cfg
    assert "max_seq_length: 4096\n" in cfg


@pytest.mark.parametrize("offset", [0, 10, 11])
def test_masked_chat_requires_a_prompt_and_supervised_tokens(offset):
    with pytest.raises(ValueError, match="train.*1"):
        validate_mlx_sequences({"train": [{}], "valid": []}, lambda rec: (range(10), offset), 10)


def test_format_checks_both_splits_before_writing(tmp_path, monkeypatch, capsys):
    model = tmp_path / "Gemma 4"
    model.mkdir()
    inputs = tmp_path / "inputs.json"
    inputs.write_text("{}")
    output = tmp_path / "dataset"
    args = [
        "lora_distill.py", "format", "--model", str(model), "--manifest", str(inputs),
        "--traces", str(inputs), "--out-dir", str(output),
    ]
    result = {"train": [{"size": 2903}], "valid": [{"size": 3280}], "stats": {}}
    monkeypatch.setattr(cli, "filter_and_format_mlx_lora", lambda *a, **kw: result)

    def load_processor(path):
        assert path == model
        return lambda rec: (range(rec["size"]), 2590)

    monkeypatch.setattr(cli, "load_mlx_chat_processor", load_processor)
    monkeypatch.setattr(sys, "argv", args + ["--max-seq-length", "2560"])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    error = capsys.readouterr().err
    assert "2 example(s)" in error and "3280" in error
    assert not output.exists()

    # Exact fit is valid. Even one truncated answer token must block a later overwrite.
    monkeypatch.setattr(sys, "argv", args + ["--max-seq-length", "3280"])
    assert cli.main() == 0
    config = output / "mlx_lora_config.yaml"
    assert "max_seq_length: 3280\n" in config.read_text()
    assert json.loads((output / "valid.jsonl").read_text()) == result["valid"][0]
    original = {p.name: p.read_bytes() for p in output.iterdir()}
    result["train"][0]["size"] = 3000
    monkeypatch.setattr(sys, "argv", args + ["--max-seq-length", "3279"])
    with pytest.raises(SystemExit):
        cli.main()
    assert "valid" in capsys.readouterr().err
    assert {p.name: p.read_bytes() for p in output.iterdir()} == original

    monkeypatch.setattr(sys, "argv", args)
    assert cli.main() == 0
    assert "max_seq_length: 4096\n" in config.read_text()
    assert result["stats"]["tokens"]["train"]["max_total_tokens"] == 3000
    assert result["stats"]["tokens"]["valid"]["max_total_tokens"] == 3280


def test_nonpositive_limit_rejected():
    with pytest.raises(ValueError, match="positive"):
        validate_mlx_sequences({"train": [], "valid": []}, lambda rec: ([], 0), 0)


def test_missing_local_model_cannot_trigger_a_download(tmp_path):
    with pytest.raises(ValueError, match="local"):
        cli.load_mlx_chat_processor(tmp_path / "missing")


def test_pilot_excludes_entire_matches_and_every_known_benchmark_item():
    matches = sorted(SAMPLE_DIR.glob("*.xg"))
    pilot = prepare_pilot(matches, cli.DEFAULT_BENCHMARKS)
    audit = pilot["audit"]
    assert audit["source_matches"] == 9
    assert audit["excluded_matches"] == 8
    assert audit["after_match_exclusion"] == 16
    assert audit["eligible_matches"] == 1
    assert pilot["item_count"] == 14
    assert len({i["source_match"] for i in pilot["items"]}) == 1
    assert all(p.name not in json.dumps(pilot) for p in matches)
    assert all(i["contrast_move"] in [c["move"] for c in i["candidates"]] for i in pilot["items"])
    assert sum(i["candidates"][-1]["rank"] == 6 for i in pilot["items"]) == 4
    with pytest.raises(ValueError, match="audit"):
        filter_and_format_mlx_lora(pilot, {"traces": []}, set(), set())


def test_pilot_protects_all_successors_in_either_orientation():
    board = BoardState.opening()
    keys = board_family(board, (3, 1))
    for _, after in generate_legal_moves(board, (3, 1)):
        assert keys & board_family(after.swap_sides(), (2, 1))
    assert keys & board_family(board.swap_sides(), (1, 1))


def test_pilot_rejects_missing_benchmark_and_unresolved_source(tmp_path):
    with pytest.raises(FileNotFoundError):
        prepare_pilot([], [tmp_path / "missing.json"])
    with pytest.raises(ValueError, match="source"):
        prepare_pilot([], [BM5_JSON])


def test_generation_only_marker_cannot_mask_the_start_of_an_answer():
    class Tokenizer:
        def apply_chat_template(self, messages, **kwargs):
            assert kwargs["add_generation_prompt"]
            return [1, 2, 3, 4]

    record = {"messages": [{"role": "user"}, {"role": "assistant"}]}
    good = cli.check_chat_prefix(lambda rec: ([1, 2, 3, 4, 5], 4), Tokenizer())
    assert good(record)[1] == 4
    bad = cli.check_chat_prefix(lambda rec: ([1, 2, 5, 6, 7], 4), Tokenizer())
    with pytest.raises(ValueError, match="prefix"):
        bad(record)


def _frozen_pair():
    items = [
        dict(benchmark_item_id=1, source_match="a", dataset_split="train",
             target_move="8/5 6/5", xgid="XGID=-b----E-C---eE---c-e----B-:0:0:1:31:0:0:0:7:10"),
        dict(benchmark_item_id=2, source_match="b", dataset_split="valid",
             target_move="8/5 6/5", xgid=json.loads(BM5_JSON.read_text())["items"][0]["xgid"]),
    ]
    return dict(items=items, match_splits={"a": "train", "b": "valid"})


def test_frozen_split_survives_filtering_and_ignores_ratio(monkeypatch):
    monkeypatch.setattr("app.evals.lora_distill.run_code_checks", lambda **kw: {"passed": True})
    traces = [{"benchmark_item_id": i, "response_text": f"Answer {i}"} for i in [2, 1]]
    for ids in [{1, 2}, {2}]:
        result = filter_and_format_mlx_lora(
            _frozen_pair(), {"traces": traces}, set(), set(),
            min_words=1, valid_ratio=0, judge_pass_item_ids=ids,
        )
        assert len(result["train"]) == int(1 in ids)
        assert [x["messages"][-1]["content"] for x in result["valid"]] == ["Answer 2"]


@pytest.mark.parametrize("key", ["source_match", "dataset_split", "benchmark_item_id", "xgid"])
def test_conflicting_match_split_fails_before_filters(key):
    manifest = _frozen_pair()
    manifest["items"][1][key] = manifest["items"][0][key]
    with pytest.raises(ValueError):
        filter_and_format_mlx_lora(manifest, {"traces": []}, set(), set())


def test_direct_profile_isolated_and_reusable(tmp_path):
    from app.evals.gemma_direct import direct_model

    source = tmp_path / "source"
    source.mkdir()
    (source / "config.json").write_text('{"model_type":"gemma4"}')
    (source / "tokenizer.json").write_text("{}")
    (source / "model.safetensors").touch()
    template = source / "chat_template.jinja"
    original = ("enable_thinking | default(false)\n"
                "{%- set thinking_text = message.get('reasoning') or message.get('reasoning_content') -%}")
    template.write_text(original)
    view = direct_model(source, tmp_path / "view")
    assert direct_model(source, view) == view
    assert (view / "model.safetensors").samefile(source / "model.safetensors")
    assert "<|channel>thought" in (view / template.name).read_text()
    assert template.read_text() == original
    template.write_text("changed")
    with pytest.raises(ValueError, match="Unsupported"):
        direct_model(source, tmp_path / "another")
