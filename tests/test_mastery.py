import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.config import load_criteria, load_kcs
from src.scoring.mastery import init_mastery


def _scores(value: float) -> dict:
    return {c: value for c in load_criteria()}


def test_bounds_are_clamped():
    assert all(v == pytest.approx(0.05) for v in init_mastery(_scores(1.0)).values())
    assert all(v == pytest.approx(0.95) for v in init_mastery(_scores(5.0)).values())


def test_linear_mapping_in_middle():
    # (3.0 - 1) / 4 = 0.5
    assert all(v == pytest.approx(0.5) for v in init_mastery(_scores(3.0)).values())


def test_returns_all_twelve_kcs():
    m = init_mastery(_scores(3.0))
    assert set(m) == {k["code"] for k in load_kcs()}


def test_kcs_of_same_criterion_share_value():
    scores = dict(zip(load_criteria(), [1.5, 2.0, 2.5, 3.0, 3.5, 4.0]))
    m = init_mastery(scores)
    for k in load_kcs():
        assert m[k["code"]] == pytest.approx((scores[k["criterion"]] - 1) / 4)
    assert m["K3"] == m["K4"] == m["K5"]          # cùng tiêu chí grammar


def test_missing_criterion_raises():
    scores = _scores(3.0)
    del scores["grammar"]
    with pytest.raises(ValueError, match="grammar"):
        init_mastery(scores)
