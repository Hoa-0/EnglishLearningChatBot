import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.eval_deberta_test import bootstrap_mcrmse, metrics, overlap_with_train  # noqa: E402


def test_overlap_counts_ids_without_leading_zeros_and_identical_texts():
    train = pd.DataFrame({"text_id_kaggle": ["078201", "A1"], "full_text": ["one essay", "two essay "]})
    test = pd.DataFrame({"text_id_kaggle": ["78201", "B2", "C3"], "full_text": ["x", "two essay", "y"]})
    assert overlap_with_train(test, train) == {"ids": 1, "texts": 1}


def test_bootstrap_interval_contains_point_estimate_and_is_deterministic():
    rng = np.random.default_rng(0)
    truth = rng.uniform(1, 5, size=(200, 6))
    pred = truth + rng.normal(0, 0.5, size=truth.shape)
    point = np.sqrt(((pred - truth) ** 2).mean(axis=0)).mean()
    lo, hi = bootstrap_mcrmse(pred, truth, n=500)
    assert lo < point < hi
    assert (lo, hi) == bootstrap_mcrmse(pred, truth, n=500)


def test_metrics_baseline_and_perfect_prediction():
    truth = np.array([[2.0, 3.0], [4.0, 5.0]])
    m = metrics(truth.copy(), truth, ["a", "b"], train_mean=np.array([3.0, 4.0]))
    assert m["mcrmse"] == 0.0 and m["rmse"] == {"a": 0.0, "b": 0.0}
    assert m["baseline_train_mean_mcrmse"] == pytest.approx(1.0)
    assert m["pred_std_ratio"] == pytest.approx(1.0)
