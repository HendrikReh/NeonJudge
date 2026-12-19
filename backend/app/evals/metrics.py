"""
Binary evaluator validation metrics shared by session analytics and the LLM judge.

Positive class = Error / Fail (Hamel & Shankar convention used across NeonJudge):
- TPR (failure recall)    = TP / (TP + FN)
- TNR (pass specificity)  = TN / (TN + FP)
"""

from __future__ import annotations

import math
from typing import Callable, Dict, Iterable, List, Optional, Tuple

SPLITS = ("train", "dev", "test")
MAX_DISAGREEMENTS = 20


def pct(num: int, den: int) -> float:
    """Percentage rounded to one decimal; 0.0 when the denominator is 0."""
    return round((num / den) * 100.0, 1) if den > 0 else 0.0


Z_95 = 1.959964


def wilson_interval(successes: float, n: float, z: float = Z_95) -> Optional[List[float]]:
    """Wilson score interval for a proportion, as [low, high] percentages (None without data)."""
    if n <= 0:
        return None
    p = successes / n
    z2 = z * z
    denom = 1 + z2 / n
    center = (p + z2 / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denom
    return [round(max(0.0, center - half) * 100.0, 1), round(min(1.0, center + half) * 100.0, 1)]


def rate_ci(per_item: Iterable[Tuple[int, int]], z: float = Z_95) -> Optional[List[float]]:
    """
    95% CI for a pass rate from per-item (successes, trials) tallies.

    With one response per item this is the plain Wilson interval. Repeated samples of the same position
    are correlated, so pooling them as independent would make the interval too narrow: instead the
    Wilson interval uses the effective sample size n / deff (Kish design effect), where deff compares
    the item-clustered variance of the pooled rate with the simple-random-sampling variance.
    """
    clusters = [(s, m) for s, m in per_item if m > 0]
    n = sum(m for _, m in clusters)
    if n == 0:
        return None
    k = len(clusters)
    p = sum(s for s, _ in clusters) / n
    if k == n:
        n_eff = float(n)
    elif k < 2 or p in (0.0, 1.0):
        n_eff = float(k)  # no spread to estimate within-item correlation from: count positions, not samples
    else:
        var_cluster = k / (k - 1) * sum((s - p * m) ** 2 for s, m in clusters) / (n * n)
        var_srs = p * (1 - p) / n
        n_eff = min(float(n), max(1.0, n * var_srs / var_cluster)) if var_cluster > 0 else float(n)
    return wilson_interval(p * n_eff, n_eff, z)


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
