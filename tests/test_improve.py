import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.config import load_criteria, load_kcs, load_settings
from src.kc.graph import SkillGraph
from src.planner.greedy import choose_kc, criterion_weights, kc_values, steps_to
from src.planner.path import ExerciseBank
from src.rl.env_v3 import OBS_DIM_V3, KC_ORDER, KnowLPEnvV3, action_mask_v3, potential
from src.sim.runner import simulate

CFG = load_settings()
CRIT = load_criteria()
KCS = [k["code"] for k in load_kcs()]
G = SkillGraph()
SCORES = [dict(zip(CRIT, s)) for s in ([2.5, 3.0, 3.5, 3.0, 2.5, 3.0], [3.5, 2.5, 3.0, 2.0, 3.5, 3.0],
                                        [2.0, 2.0, 2.5, 2.5, 2.0, 2.5], [4.9] * 6)]
SIG = {c: 0.47 for c in CRIT}


def bank():
    rows = [{"id": 100 * int(k[1:]) + i, "kc": k, "difficulty": (0.2, 0.5, 0.8)[i % 3], "type": "fix"}
            for k in KCS for i in range(40)]
    return ExerciseBank(rows)


# --- KnowLP-G ------------------------------------------------------------------
def test_weights_are_one_over_kcs_of_goal_criteria():
    w = criterion_weights(["grammar", "phraseology"])          # MR3: grammar 4 KC, phraseology 2 KC
    assert w == {"K3": 0.25, "K4": 0.25, "K5": 0.25, "K13": 0.25, "K8": 0.5, "K14": 0.5}


def test_steps_to_follows_expected_dynamics():
    assert steps_to(0.7, 0.625, 0.15) == 0
    assert steps_to(0.6, 0.625, 0.15) == 1
    assert steps_to(0.3, 0.625, 0.15) == 4         # 0.3 -> 0.405 -> 0.494 -> 0.570 -> 0.634


def test_greedy_prefers_lowest_mastery_and_interleaves():
    w = criterion_weights(["grammar"])                # K3, K4, K5, K13: không có tiên quyết
    m = {k: 0.9 for k in KCS}
    m.update(K3=0.4, K4=0.5, K5=0.45)                 # K13 = 0.9 (đã vững)
    assert choose_kc(m, w, G, CFG) == "K3"
    m["K3"] = 0.55                                    # sau khi luyện K3, KC khác trở thành lời hơn
    assert choose_kc(m, w, G, CFG) == "K5"


def test_greedy_never_stops_even_when_everything_above_theta():
    w = criterion_weights(["grammar"])
    m = {k: 0.95 for k in KCS}
    assert choose_kc(m, w, G, CFG) in {"K3", "K4", "K5", "K13"}


def test_prerequisite_chosen_only_when_unblocking_pays():
    w = criterion_weights(["cohesion"])               # K11 <- K10
    m = {k: 0.9 for k in KCS}
    m.update(K10=0.6, K11=0.3, K12=0.9)               # K10 sắp đạt θ_pre (1 bài) và mở khóa K11
    vals = kc_values(m, w, G, 0.15, 0.625, 0.5, 10)
    assert vals["K10"] > vals["K11"]
    m["K10"] = 0.05                                   # cần quá nhiều bài -> không đáng
    vals = kc_values(m, w, G, 0.15, 0.625, 0.5, 10)
    assert vals["K10"] < vals["K11"]


@pytest.mark.parametrize("policy", ["knowlp_g"])
def test_knowlp_g_in_simulate_is_deterministic_and_never_reviews(policy):
    rows = simulate(policy, SCORES, bank(), G, CFG, SIG, (5, 20), 0, budget=True)
    assert rows == simulate(policy, SCORES, bank(), G, CFG, SIG, (5, 20), 0, budget=True)
    assert all(r["n_done"] == r["steps"] and r["n_review"] == 0 for r in rows)


def test_greedy_without_graph_never_leaves_goal_criteria():
    from src.sim.runner import make_policy
    kcs = load_kcs()
    in_goal = {k["code"] for k in kcs if k["criterion"] == "cohesion"}
    m = {k: 0.9 for k in KCS}
    m.update(K10=0.6, K11=0.3, K12=0.9)               # như trên: KnowLP-G chọn tiên quyết K10 (ngoài tiêu chí)
    rng = __import__("random").Random(0)
    with_graph = make_policy("knowlp_g", [], G, bank(), CFG, crit=["cohesion"])
    assert with_graph.next(dict(m), rng)[0] == "K10"
    pol = make_policy("greedy_nograph", [], G, bank(), CFG, crit=["cohesion"])
    for _ in range(30):
        kc, ex, _agent = pol.next(m, rng)
        assert kc in in_goal
        pol.observe(kc, ex, 0.0, 0)
        m[kc] = min(0.99, m[kc] + 0.05)


def test_greedy_without_graph_in_simulate_runs_full_budget():
    rows = simulate("greedy_nograph", SCORES, bank(), G, CFG, SIG, (5, 20), 0, budget=True)
    assert all(r["n_done"] == r["steps"] and r["n_review"] == 0 for r in rows)


# --- PPO v3 --------------------------------------------------------------------
def test_v3_mask_contains_goal_criteria_and_weak_prereqs_only():
    in_crit = set(criterion_weights(["cohesion"]))    # K11, K12
    m = {k: 0.9 for k in KCS}
    m.update(K10=0.5, K9=0.7, K2=0.3)
    mask = dict(zip(KC_ORDER, action_mask_v3(m, in_crit, G, 0.625)))
    assert mask["K11"] and mask["K12"] and mask["K10"] and mask["K2"]
    assert not mask["K9"] and not mask["K3"] and not mask["K1"]


def test_potential_is_estimated_e_p():
    crit = ["grammar"]
    start = {c: 3.0 for c in CRIT}
    m = {k: 0.5 for k in KCS}                         # 1 + 4·0.5 = 3.0 -> Φ = 0
    assert potential(m, start, crit) == pytest.approx(0.0)
    m.update(K3=1.0, K4=1.0, K5=1.0, K13=1.0)         # 5.0 -> Φ = 1
    assert potential(m, start, crit) == pytest.approx(1.0)


def test_v3_env_episode_length_and_reward_telescopes():
    env = KnowLPEnvV3(SCORES, bank(), G, CFG, sigma=SIG)
    for seed in range(3):
        obs, info = env.reset(seed=seed)
        assert obs.shape == (OBS_DIM_V3,) and 10 <= info["length"] <= 40
        phi0, total, done, rng = env.phi, 0.0, False, np.random.default_rng(seed)
        while not done:
            a = int(rng.choice(np.flatnonzero(env.action_masks())))
            obs, r, done, _, inf = env.step(a)
            total += r
        assert env.n_done == info["length"]
        assert total == pytest.approx((inf["e_p_obs"] or 0.0) - phi0)


def test_sim_config_carries_estimated_learner_params_into_every_scenario():
    from scripts.run_improve import sim_config
    cfg = load_settings()
    est = {"K5": {"learn": 0.02, "slip": 0.05}}
    assert sim_config(cfg, None, None) is cfg["sim"]
    s = sim_config(cfg, 0.3, est)
    assert s["prereq_learn_factor"] == 0.3 and s["learner_bkt"] == est
    assert sim_config(cfg, None, est)["learner_bkt"] == est and "learner_bkt" not in cfg["sim"]


def test_ci_by_learner_averages_seeds_before_testing():
    import pandas as pd
    from scripts.run_improve import ci_by_learner
    rows = []
    for learner, gap in enumerate([0.01, 0.03, 0.02, 0.04]):
        for seed in range(5):
            noise = 0.1 * (seed - 2)                   # cùng nhiễu cho cả hai chính sách -> triệt tiêu khi trừ
            rows += [{"scenario": "s", "steps": 10, "seed": seed, "learner": learner, "policy": "knowlp_g",
                      "e_p_true": 0.5 + gap + noise},
                     {"scenario": "s", "steps": 10, "seed": seed, "learner": learner, "policy": "greedy_nograph",
                      "e_p_true": 0.5 + noise}]
    ci = ci_by_learner(pd.DataFrame(rows))
    r = ci[ci["vs"] == "greedy_nograph"].iloc[0]
    assert r["n_learners"] == 4
    assert r["mean_diff"] == pytest.approx(0.025)
    assert r["ci_low"] < 0.025 < r["ci_high"] and r["ci_low"] > 0
