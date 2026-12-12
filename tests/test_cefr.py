import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.analysis.cefr import LEVELS, CefrModel, features, fit_ordinal, interval, map_label, predict_proba
from src.config import load_criteria


def test_levels_and_label_mapping():
    assert LEVELS == ["A2", "A2+", "B1", "B1+", "B2", "B2+", "C1", "C1+", "C2"]
    assert map_label("A1") == "A2" and map_label("A1+") == "A2" and map_label("B2+") == "B2+"


def test_features_order_and_missing_mattr():
    scores = {c: float(i) for i, c in enumerate(load_criteria())}
    f = features(scores, {"avg_sentence_len": 14.0, "mattr": None})
    assert f == [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 14.0, 0.0]


def _synthetic(n=1500, seed=0):
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n, 3))
    latent = 1.5 * X[:, 0] - 0.8 * X[:, 1] + rng.logistic(size=n) * 0.7
    y = np.digitize(latent, np.quantile(latent, np.linspace(0, 1, 10)[1:-1]))
    return X, y


def test_fit_ordinal_learns_direction_and_ordered_cuts():
    X, y = _synthetic()
    m = fit_ordinal(X[:1200], y[:1200], l2=1e-2)
    assert m["w"][0] > 0 and m["w"][1] < 0 and abs(m["w"][2]) < 0.3
    assert all(a < b for a, b in zip(m["cuts"], m["cuts"][1:])) and len(m["cuts"]) == len(LEVELS) - 1
    p = predict_proba(m, X[1200:])
    assert p.shape == (300, len(LEVELS)) and np.allclose(p.sum(1), 1) and (p >= 0).all()
    exact = (p.argmax(1) == y[1200:]).mean()
    baseline = (y[1200:] == np.bincount(y[:1200]).argmax()).mean()
    assert exact > baseline + 0.1


def test_interval_contains_mode_is_contiguous_and_reaches_mass():
    p = np.array([0.02, 0.05, 0.3, 0.35, 0.2, 0.05, 0.02, 0.01, 0.0])
    lo, hi, mode = interval(p, 0.8)
    assert mode == 3 and lo <= mode <= hi
    assert p[lo:hi + 1].sum() >= 0.8 and (lo, hi) == (2, 4)


def test_interval_picks_shortest():
    p = np.array([0.0, 0.0, 0.0, 0.1, 0.45, 0.4, 0.05, 0.0, 0.0])
    assert interval(p, 0.8)[:2] == (4, 5)


def test_interval_peaked_distribution_is_single_level():
    p = np.zeros(9)
    p[6] = 0.95
    p[5] = 0.05
    assert interval(p, 0.8) == (6, 6, 6)


def _model_file(tmp_path, **over):
    d = len(load_criteria()) + 2
    data = {"version": "cefr_v1", "levels": LEVELS, "mean": [3.0] * 6 + [15.0, 0.7], "std": [0.5] * 6 + [4.0, 0.05],
            "w": [0.6] * 6 + [0.1, 0.2], "cuts": [-4.0, -3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0],
            "mattr_window": 50, "test": {"within_interval": 0.81, "n": 380}}
    assert len(data["w"]) == d
    data.update(over)
    p = tmp_path / "cefr.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def test_load_missing_file_returns_none(tmp_path):
    assert CefrModel.load(tmp_path / "nope.json") is None


ESSAY = "I think that people should travel more. It helps them learn about other cultures. " * 10


@pytest.mark.parametrize("value", [1.0, 3.0, 5.0, 50.0, -50.0])
def test_estimate_extreme_scores_give_valid_interval(tmp_path, value):
    m = CefrModel.load(_model_file(tmp_path))
    out = m.estimate({c: value for c in load_criteria()}, ESSAY)
    assert out["label"] in LEVELS and out["low"] in LEVELS and out["high"] in LEVELS
    assert LEVELS.index(out["low"]) <= LEVELS.index(out["label"]) <= LEVELS.index(out["high"])
    assert all(math.isfinite(v) for v in out["probs"].values())
    assert sum(out["probs"].values()) == pytest.approx(1.0)


def test_estimate_long_essay_and_higher_scores_rank_higher(tmp_path):
    m = CefrModel.load(_model_file(tmp_path))
    low = m.estimate({c: 2.0 for c in load_criteria()}, ESSAY)
    high = m.estimate({c: 4.5 for c in load_criteria()}, ESSAY * 12)        # ~1000 từ
    assert LEVELS.index(high["label"]) > LEVELS.index(low["label"])


def test_estimate_zero_std_feature_does_not_produce_nan(tmp_path):
    m = CefrModel.load(_model_file(tmp_path, std=[0.5] * 6 + [0.0, 0.05]))
    out = m.estimate({c: 3.0 for c in load_criteria()}, ESSAY)
    assert all(math.isfinite(v) for v in out["probs"].values())


def test_train_script_reports_test_metrics_on_synthetic_rows():
    from scripts.train_cefr import train
    rng = np.random.default_rng(1)
    rows, crit = [], load_criteria()
    for i in range(360):
        lvl = int(rng.integers(0, len(LEVELS)))
        base = 2.0 + lvl * 0.3
        r = {c: f"{base + rng.normal(0, 0.3):.3f}" for c in crit}
        words = " ".join(f"w{j % (20 + lvl * 5)}" for j in range(160 if i % 2 else 120))
        r.update(label=LEVELS[lvl], split=["train", "train", "train", "dev", "test"][i % 5],
                 n_words=str(160 if i % 2 else 120), text=words + ".")
        rows.append(r)
    data, report = train(rows, window=50, mass=0.8)
    assert report["test_all"]["n"] == 72 and report["test_150w"]["n"] == 36
    assert report["test_all"]["within_one"] > report["test_all"]["baseline_within_one"]
    assert data["test"] == report["test_150w"] and len(data["w"]) == 8
    assert CefrModel(data).estimate({c: 4.5 for c in crit}, "Some text here.")["label"] in LEVELS
