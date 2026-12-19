"""
Binary evaluator validation metrics shared by session analytics and the LLM judge.

Positive class = Error / Fail (Hamel & Shankar convention used across NeonJudge):
- TPR (failure recall)    = TP / (TP + FN)
- TNR (pass specificity)  = TN / (TN + FP)
"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional

SPLITS = ("train", "dev", "test")
MAX_DISAGREEMENTS = 20


def pct(num: int, den: int) -> float:
    """Percentage rounded to one decimal; 0.0 when the denominator is 0."""
    return round((num / den) * 100.0, 1) if den > 0 else 0.0


def normalize_split(split: Optional[str]) -> str:
    """Dataset split of a benchmark item; anything unknown counts as `dev`."""
    return split if split in SPLITS else "dev"


class ConfusionMatrices:
    """Confusion matrix per split ('all' plus train/dev/test) with FP/FN disagreement samples."""

    def __init__(self) -> None:
        self._cm: Dict[str, dict] = {
            sp: {"tp": 0, "fp": 0, "tn": 0, "fn": 0, "disagreements": []} for sp in ("all", *SPLITS)
        }

    def add(
        self,
        split: str,
        actual_error: bool,
        predicted_error: bool,
        disagreement: Optional[Callable[[str], dict]] = None,
    ) -> None:
        """
        Count one labelled item in `all` and its split. For FP/FN, `disagreement(kind)` builds the
        record stored for review ("FP" = predicted error on a human pass, "FN" = missed human fail).
        """
        if actual_error and predicted_error:
            key, kind = "tp", None
        elif not actual_error and predicted_error:
            key, kind = "fp", "FP"
        elif not actual_error and not predicted_error:
            key, kind = "tn", None
        else:
            key, kind = "fn", "FN"
        record = disagreement(kind) if (kind and disagreement) else None
        for sp in ("all", split):
            cm = self._cm[sp]
            cm[key] += 1
            if record is not None:
                cm["disagreements"].append(record)

    def finalize(self) -> Dict[str, dict]:
        out: Dict[str, dict] = {}
        for sp, cm in self._cm.items():
            tp, fp, tn, fn = cm["tp"], cm["fp"], cm["tn"], cm["fn"]
            out[sp] = {
                "tp": tp,
                "fp": fp,
                "tn": tn,
                "fn": fn,
                "tpr": pct(tp, tp + fn) if (tp + fn) > 0 else None,
                "tnr": pct(tn, tn + fp) if (tn + fp) > 0 else None,
                "disagreements": cm["disagreements"][:MAX_DISAGREEMENTS],
            }
        return out


__all__: List[str] = ["ConfusionMatrices", "MAX_DISAGREEMENTS", "SPLITS", "normalize_split", "pct"]
