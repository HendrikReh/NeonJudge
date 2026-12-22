"""Offline audit of the teacher pool, before generating any training labels."""

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path

from ..engine.board import BoardState
from ..engine.moves import generate_legal_moves
from ..engine.xgid import decode_xgid
from ..parsers import parse_match_file
from .lora_distill import canonical_xgid_and_board_key, extract_distill_manifest


def board_family(board: BoardState, dice: tuple[int, int]) -> set[tuple[int, ...]]:
    """Compare roots and legal end boards independent of score, dice and perspective."""
    def key(b: BoardState) -> tuple[int, ...]:
        return min(tuple(b.points), tuple(b.swap_sides().points))

    return {key(board)} | {key(after) for _, after in generate_legal_moves(board, dice)}


def prepare_pilot(matches: Sequence[Path], benchmarks: Sequence[Path], min_blunder: float = 0.030) -> dict:
    """Keep the original sample corpus intact and return only pseudonymous review data."""
    sources = {p.name: p for p in matches}
    if len(sources) != len(matches):
        raise ValueError("Ambiguous source match filenames")
    excluded = set()
    protected = set()
    benchmarks_by_match = {}
    hashes = {}
    for path in benchmarks:
        raw = path.read_bytes()
        hashes[path.name] = hashlib.sha256(raw).hexdigest()
        for item in json.loads(raw)["items"]:
            split = item.get("split", item.get("dataset_split"))
            if split not in {"dev", "test", "train"}:
                raise ValueError("Missing or unknown benchmark split")
            position = decode_xgid(item["xgid"])
            protected.update(board_family(position.on_roll_view()[0], position.dice))
            # The synthetic benchmark has no source matches. Still protect its boards.
            if split != "train" and item.get("source_match"):
                name = item["source_match"]
                if name not in sources:
                    raise ValueError("Cannot resolve a protected source match")
                excluded.add(name)
                benchmarks_by_match.setdefault(name, set()).add(canonical_xgid_and_board_key(item["xgid"])[0])
    if not excluded:
        raise ValueError("No match-level holdout source was supplied")

    # Also exclude renamed copies by their parsed game/turn sequence.
    identities = {}
    for name, path in sources.items():
        parsed = parse_match_file(path.read_bytes(), name)
        sequence = [canonical_xgid_and_board_key(p.xgid)[0] for p in parsed.positions]
        identities[name] = hashlib.sha256("\n".join(sequence).encode()).hexdigest()
        if name in excluded:
            if not benchmarks_by_match[name].issubset(sequence):
                raise ValueError("Holdout XGID does not belong to the declared source match")
            for pos in parsed.positions:
                protected.update(board_family(pos.board, pos.dice))
    blocked = {identities[name] for name in excluded}
    eligible = [p for p in matches if identities[p.name] not in blocked]
    manifest = extract_distill_manifest(eligible, set(), set(), min_blunder=min_blunder,
                                        benchmark_name="Gemma 4 offline candidate audit")
    kept = []
    for item in manifest["items"]:
        board = BoardState(item["board"]["points"])
        if board_family(board, tuple(item["dice"])) & protected:
            continue
        item["source_match"] = identities[item["source_match"]]
        item["benchmark_item_id"] = len(kept) + 1
        kept.append(item)
    audit = {
        "benchmark_sha256": hashes,
        "source_matches": len(matches),
        "excluded_matches": len(matches) - len(eligible),
        "after_match_exclusion": manifest["item_count"],
        "protected_board_keys": len(protected),
        "board_overlaps": manifest["item_count"] - len(kept),
        "eligible_matches": len({item["source_match"] for item in kept}),
    }
    return {
        "audit_only": True, "audit": audit, "items": kept, "item_count": len(kept),
        "min_blunder": min_blunder,
    }
