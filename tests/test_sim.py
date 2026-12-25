import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.config import load_criteria, load_kcs, load_settings
from src.kc.graph import SkillGraph
from src.planner.path import ExerciseBank
from src.sim.learner import SimLearner
from src.sim.runner import POLICIES, simulate

CFG = load_settings()
CRIT = load_criteria()
KCS = [k["code"] for k in load_kcs()]
G = SkillGraph()
THETA = CFG["mastery"]["theta"]
# Kiểm tra hợp lý theo θ của giao thức tự dừng: người học đã ở trần thì không cần bài. Điều kiện số câu đúng làm họ luôn phải làm
# vài bài (kiểm riêng ở test_goal_kcs_need_min_correct_answers), nên các test này tắt điều kiện đó.
CFG_THETA_ONLY = dict(CFG, mastery=dict(CFG["mastery"], min_correct=0))


def bank():
    rows = [{"id": 100 * int(k[1:]) + i, "kc": k, "difficulty": (0.2, 0.5, 0.8)[i % 3], "type": "fix"}
            for k in KCS for i in range(40)]
    return ExerciseBank(rows)


def learner(scores=None, seed=0, noise=None):
    cfg = dict(CFG["sim"], init_kc_noise=CFG["sim"]["init_kc_noise"] if noise is None else noise)
    return SimLearner(scores or {c: 3.0 for c in CRIT}, random.Random(seed), G, CFG, sim_cfg=cfg)


# --- người học giả lập ----------------------------------------------------------
def test_hidden_mastery_starts_from_scores():
    sl = learner(dict(zip(CRIT, [1.4, 2.0, 3.0, 3.8, 4.6, 5.0])), noise=0.0)
    kc_crit = {k["code"]: k["criterion"] for k in load_kcs()}
    for k in KCS:
        expect = min(0.95, max(0.05, ({c: s for c, s in zip(CRIT, [1.4, 2.0, 3.0, 3.8, 4.6, 5.0])}[kc_crit[k]] - 1) / 4))
        assert sl.h[k] == pytest.approx(expect)
    assert sl.true_scores()["vocabulary"] == pytest.approx(3.0)


def test_noise_between_kcs_of_same_criterion():
    sl = learner({c: 3.0 for c in CRIT}, noise=0.05)
    assert len({round(sl.h[k], 6) for k in ["K3", "K4", "K5"]}) == 3


def test_p_correct_depends_on_mastery_and_guess():
    sl = learner(noise=0.0)
    sl.h["K12"] = 0.9                                   # K12 không có KC tương đồng -> không có slip cộng thêm
    p_hi = sl.p_correct("K12", "fix")
    sl.h["K12"] = 0.2
    assert sl.p_correct("K12", "fix") < p_hi
    assert sl.p_correct("K12", "choose") > sl.p_correct("K12", "fix")   # guess 0.5 > 0.1


def test_confusion_slip_when_similar_kc_unmastered_and_decays_with_comparison_practice():
    sl = learner(noise=0.0)                             # mọi KC 0.5 < θ
    base = sl.h["K3"] * (1 - CFG["bkt"]["slip"]) + (1 - sl.h["K3"]) * 0.1
    assert sl.p_correct("K3", "fix") == pytest.approx(base - sl.h["K3"] * CFG["sim"]["confusion_slip"])
    sl.practice("K4")                                   # K4 tương đồng với K3
    sl.practice("K4")
    assert sl.p_correct("K3", "fix") == pytest.approx(base)          # 0.1 - 2 x 0.05 = 0


def test_confusion_off_once_similar_kcs_mastered():
    sl = learner(noise=0.0)
    sl.h["K4"] = 0.9                                    # K3 chỉ tương đồng với K4
    sl.h["K3"] = 0.5
    assert sl.p_correct("K3", "fix") == pytest.approx(0.5 * 0.9 + 0.5 * 0.1)


def test_learning_halved_when_prerequisite_unmastered():
    sl = learner(noise=0.0)                             # K10 có tiên quyết K3, K4, K9 = 0.5 < θ
    h0 = sl.h["K10"]
    sl.practice("K10")
    slow = sl.h["K10"] - h0
    sl2 = learner(noise=0.0)
    for p in ("K3", "K4", "K9"):
        sl2.h[p] = 0.9
    sl2.practice("K10")
    fast = sl2.h["K10"] - h0
    assert slow == pytest.approx(fast * CFG["sim"]["prereq_learn_factor"])
    assert fast == pytest.approx((1 - h0) * CFG["bkt"]["learn"])


def test_observed_scores_noise_and_clipping():
    sl = learner(noise=0.0)
    assert sl.observed({c: 0.0 for c in CRIT}, random.Random(0)) == sl.true_scores()
    obs = sl.observed({c: 5.0 for c in CRIT}, random.Random(1))
    assert all(1.0 <= v <= 5.0 for v in obs.values())


# --- mô phỏng ----------------------------------------------------------------------
SCORES = [dict(zip(CRIT, s)) for s in ([2.5, 3.0, 3.5, 3.0, 2.5, 3.0], [3.5, 2.5, 3.0, 2.0, 3.5, 3.0],
                                        [2.0, 2.0, 2.5, 2.5, 2.0, 2.5])]
SIG = {c: 0.47 for c in CRIT}


def run(policy, scores=SCORES, steps=(5, 10), seed=0, sigma=SIG, cfg=CFG):
    return simulate(policy, scores, bank(), G, cfg, sigma, steps, seed)


def test_policies_are_the_four_from_the_roadmap():
    assert set(POLICIES) == {"random", "fixed", "knowlp_no_s", "knowlp"}


@pytest.mark.parametrize("policy", ["random", "fixed", "knowlp_no_s", "knowlp"])
def test_simulation_is_deterministic(policy):
    assert run(policy) == run(policy)


def test_rows_per_learner_and_checkpoint():
    rows = run("knowlp")
    assert len(rows) == len(SCORES) * 2
    assert {r["steps"] for r in rows} == {5, 10}
    assert all(r["n_done"] <= r["steps"] for r in rows)


def test_same_learners_and_same_diagnosis_noise_across_policies():
    a, b = run("random"), run("knowlp")
    for ra, rb in zip(a, b):
        assert ra["learner"] == rb["learner"] and ra["start_obs"] == rb["start_obs"]
        assert ra["goal_criteria"] == rb["goal_criteria"]


def test_knowlp_no_s_never_uses_s_agent_and_full_may():
    assert all(r["n_s"] == 0 for r in run("knowlp_no_s"))
    assert all(r["n_s"] == 0 for r in run("fixed")) and all(r["n_s"] == 0 for r in run("random"))


def test_mastered_learners_without_noise_get_no_exercise_and_e_p_zero():
    rows = run("knowlp", scores=[{c: 4.9 for c in CRIT}] * 20, steps=(10,), sigma={c: 0.0 for c in CRIT},
               cfg=CFG_THETA_ONLY)
    assert all(r["n_done"] == 0 for r in rows)                        # không có KC mục tiêu chưa vững
    assert all(abs(r["e_p_true"]) < 1e-9 for r in rows if r["e_p_true"] is not None)


def test_mastered_learners_with_noise_have_true_e_p_near_zero():
    # nhiễu chẩn đoán có thể kéo điểm quan sát xuống dưới 4,0 nên vẫn có vài bài, nhưng mastery ẩn đã ở trần
    rows = run("knowlp", scores=[{c: 4.9 for c in CRIT}] * 20, steps=(10,), cfg=CFG_THETA_ONLY)
    vals = [r["e_p_true"] for r in rows if r["e_p_true"] is not None]
    assert abs(sum(vals) / len(vals)) < 0.05


@pytest.mark.parametrize("policy", ["fixed", "knowlp"])
def test_goal_kcs_need_min_correct_answers(policy):
    # điểm quan sát 4,9 (mastery 0,95) nhưng chưa có câu đúng nào: mọi KC thuộc 2 tiêu chí thấp nhất vẫn là mục tiêu
    rows = run(policy, scores=[{c: 4.9 for c in CRIT}] * 5, steps=(60,), sigma={c: 0.0 for c in CRIT})
    for r in rows:
        assert r["n_goal_kc"] > 0
        assert r["n_done"] >= 3 * r["n_goal_kc"]                      # ít nhất 3 câu (đúng) mỗi KC trước khi dừng


def test_practice_improves_true_scores_on_average():
    rows = run("knowlp", scores=SCORES * 10, steps=(10,), sigma={c: 0.0 for c in CRIT})
    vals = [r["e_p_true"] for r in rows if r["e_p_true"] is not None]
    assert sum(vals) / len(vals) > 0


# --- MR5: ngân sách cố định ------------------------------------------------------
def run_budget(policy, scores=SCORES, steps=(5, 30), seed=0, sigma=SIG, cfg=CFG):
    return simulate(policy, scores, bank(), G, cfg, sigma, steps, seed, budget=True)


@pytest.mark.parametrize("policy", ["random", "fixed", "knowlp_no_s", "knowlp"])
def test_budget_mode_does_exactly_n_exercises(policy):
    rows = run_budget(policy)
    assert all(r["n_done"] == r["steps"] for r in rows)
    assert run_budget(policy) == rows                                 # tất định


def test_budget_mode_reviews_only_after_policy_stops():
    for pol in ("random", "knowlp"):
        day9 = {r["learner"]: r["n_done"] for r in run(pol, steps=(5,))}
        for r in run_budget(pol, steps=(5,)):
            if day9[r["learner"]] == 5:                               # ngày 9 chưa dừng trong 5 bước đầu
                assert r["n_review"] == 0
            else:                                                     # đã dừng -> phần thiếu được bù bằng bài ôn
                assert r["n_review"] == 5 - day9[r["learner"]]


def test_budget_mode_matches_day9_before_first_review():
    a, b = run("fixed", steps=(5, 30)), run_budget("fixed")
    for ra, rb in zip(a, b):
        if rb["n_review"] == 0:                                       # chưa ôn bài nào -> giống hệt ngày 9
            assert ra["e_p_true"] == rb["e_p_true"] and ra["n_done"] == rb["n_done"]


def test_budget_mode_handles_learners_without_goal_kcs():
    rows = run_budget("knowlp", scores=[{c: 4.9 for c in CRIT}] * 5, steps=(10,), sigma={c: 0.0 for c in CRIT},
                      cfg=CFG_THETA_ONLY)
    assert all(r["n_goal_kc"] == 0 and r["n_done"] == 10 and r["n_review"] == 10 for r in rows)


# --- người học giả dùng tham số ước lượng từ dữ liệu thật (sim.learner_bkt) -------------------------
def _with_kc_bkt(kc_params):
    cfg = dict(CFG["sim"], init_kc_noise=0.0, learner_bkt=kc_params)
    return SimLearner({c: 3.0 for c in CRIT}, random.Random(0), G, CFG, sim_cfg=cfg)


def test_learner_uses_per_kc_learn_and_slip_when_given():
    base, est = learner(noise=0.0), _with_kc_bkt({"K5": {"learn": 0.4, "slip": 0.3}})
    est.confusion = dict.fromkeys(est.confusion, 0.0)
    base.confusion = dict.fromkeys(base.confusion, 0.0)
    h = est.h["K5"]
    assert est.p_correct("K5", "fix") == pytest.approx(h * 0.7 + (1 - h) * CFG["bkt"]["guess"]["fix"])
    assert est.p_correct("K4", "fix") == pytest.approx(base.p_correct("K4", "fix"))   # KC không có: tham số chung
    before = est.h["K5"]
    est.practice("K5")
    factor = CFG["sim"]["prereq_learn_factor"] if any(est.h[p] < THETA for p in G.prereqs("K5")) else 1.0
    assert est.h["K5"] == pytest.approx(before + (1 - before) * 0.4 * factor)


def test_learner_bkt_from_settings_block():
    from src.sim.learner import learner_bkt_from
    block = {"K5": {"prior": 0.6, "learn": 0.02, "guess": 0.3, "slip": 0.05, "n_attempts": 10}}
    assert learner_bkt_from(block) == {"K5": {"learn": 0.02, "slip": 0.05}}
