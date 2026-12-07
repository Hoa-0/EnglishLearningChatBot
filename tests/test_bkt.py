import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.bkt.model import bkt_update, guess_for, posterior
from src.config import load_settings

P = load_settings()["bkt"]
GRID = [0.01, 0.05, 0.1, 0.2, 0.3, 0.45, 0.6, 0.75, 0.9, 0.95, 0.99]
TYPES = ["choose", "mcq4", "fill", "fix", "order"]
# Điểm cân bằng khi trả lời sai (bước học bù đúng lượng giảm): choose 0.1875, mcq4 0.1731, còn lại 0.1687.
# Trên mức này trả lời sai làm mastery giảm.
WRONG_DECREASES_FROM = 0.19


def test_guess_by_exercise_type():
    assert guess_for("choose", P) == 0.5
    assert guess_for("mcq4", P) == 0.25
    assert guess_for("fill", P) == guess_for("fix", P) == guess_for("order", P) == 0.1
    with pytest.raises(ValueError):
        guess_for("essay", P)


@pytest.mark.parametrize("kind", TYPES)
def test_correct_always_increases(kind):
    for m in GRID:
        assert bkt_update(m, True, kind, P) > m, (kind, m)


@pytest.mark.parametrize("kind", TYPES)
def test_wrong_always_lowers_posterior_before_learning(kind):
    for m in GRID:
        assert posterior(m, False, kind, P) < m, (kind, m)


@pytest.mark.parametrize("kind", TYPES)
def test_wrong_lowers_mastery_above_equilibrium(kind):
    for m in [x for x in GRID if x >= WRONG_DECREASES_FROM]:
        assert bkt_update(m, False, kind, P) < m, (kind, m)


@pytest.mark.parametrize("kind", TYPES)
def test_wrong_below_equilibrium_moves_up_towards_it(kind):
    # BKT chuẩn: mỗi lần làm bài là một cơ hội học, nên mastery rất thấp được kéo lên điểm cân bằng
    for m in [0.01, 0.05, 0.1]:
        r = bkt_update(m, False, kind, P)
        assert m < r < WRONG_DECREASES_FROM, (kind, m, r)


@pytest.mark.parametrize("kind", TYPES)
def test_result_always_strictly_inside_0_1(kind):
    for m in [1e-9, *GRID, 1 - 1e-9]:
        for ok in (True, False):
            r = bkt_update(m, ok, kind, P)
            assert 0 < r < 1, (kind, m, ok, r)


def test_choose_is_weaker_evidence_than_fix():
    for m in GRID:
        # đúng: mastery thay đổi ít hơn
        assert bkt_update(m, True, "choose", P) - m < bkt_update(m, True, "fix", P) - m, m
        # sai: hậu nghiệm giảm ít hơn
        assert m - posterior(m, False, "choose", P) < m - posterior(m, False, "fix", P), m


@pytest.mark.parametrize("ok", [True, False])
def test_matches_standard_bkt_formula(ok):
    m, s, g, l = 0.4, P["slip"], 0.1, P["learn"]
    post = m * (1 - s) / (m * (1 - s) + (1 - m) * g) if ok else m * s / (m * s + (1 - m) * (1 - g))
    assert bkt_update(m, ok, "fix", P) == pytest.approx(post + (1 - post) * l)
