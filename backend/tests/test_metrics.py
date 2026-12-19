"""Shared evaluator-validation metrics (NeonJudge-xn1.9). Positive class = Error / Fail."""

from app.evals.metrics import MAX_DISAGREEMENTS, ConfusionMatrices, normalize_split, pct


def test_pct_and_split_normalization():
    assert pct(1, 3) == 33.3
    assert pct(5, 0) == 0.0
    assert normalize_split("test") == "test"
    assert normalize_split(None) == "dev"
    assert normalize_split("holdout") == "dev"


def test_confusion_matrix_counts_rates_and_disagreements():
    cm = ConfusionMatrices()
    note = lambda kind: {"type": kind}  # noqa: E731
    cm.add("dev", actual_error=True, predicted_error=True, disagreement=note)    # TP
    cm.add("dev", actual_error=True, predicted_error=False, disagreement=note)   # FN
    cm.add("test", actual_error=False, predicted_error=True, disagreement=note)  # FP
    cm.add("test", actual_error=False, predicted_error=False, disagreement=note)  # TN
    cm.add("test", actual_error=False, predicted_error=False)                    # TN, no record needed
    out = cm.finalize()

    assert {k: out["all"][k] for k in ("tp", "fp", "tn", "fn")} == {"tp": 1, "fp": 1, "tn": 2, "fn": 1}
    assert out["all"]["tpr"] == 50.0 and out["all"]["tnr"] == 66.7
    assert [d["type"] for d in out["all"]["disagreements"]] == ["FN", "FP"]
    assert out["dev"]["tnr"] is None  # no actual passes in dev
    assert out["train"] == {"tp": 0, "fp": 0, "tn": 0, "fn": 0, "tpr": None, "tnr": None, "disagreements": []}


def test_disagreements_are_capped():
    cm = ConfusionMatrices()
    for _ in range(MAX_DISAGREEMENTS + 5):
        cm.add("dev", actual_error=False, predicted_error=True, disagreement=lambda kind: {"type": kind})
    out = cm.finalize()
    assert out["all"]["fp"] == MAX_DISAGREEMENTS + 5
    assert len(out["all"]["disagreements"]) == MAX_DISAGREEMENTS
