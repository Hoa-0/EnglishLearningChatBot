import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.config import load_criteria, load_kcs, load_settings
from src.kc.graph import SkillGraph
from src.planner.path import ExerciseBank, PathState
from src.rl.env import KC_ORDER, OBS_DIM, KnowLPEnv, action_mask, s_detour_kc, split_ids
from src.sim.runner import POLICIES, POLICIES_RL, simulate

CFG = load_settings()
CRIT = load_criteria()
KCS = [k["code"] for k in load_kcs()]
G = SkillGraph()
L = CFG["planner"]["path_length"]
THETA, THETA_PRE = CFG["mastery"]["theta"], CFG["planner"]["theta_pre"]
SCORES = [dict(zip(CRIT, s)) for s in ([2.5, 3.0, 3.5, 3.0, 2.5, 3.0], [3.5, 2.5, 3.0, 2.0, 3.5, 3.0],
                                        [2.0, 2.0, 2.5, 2.5, 2.0, 2.5], [4.9] * 6)]
SIG = {c: 0.47 for c in CRIT}


def bank():
    rows = [{"id": 100 * int(k[1:]) + i, "kc": k, "difficulty": (0.2, 0.5, 0.8)[i % 3], "type": "fix"}
            for k in KCS for i in range(40)]
    return ExerciseBank(rows)


def make_env(scores=SCORES):
    return KnowLPEnv(scores, bank(), G, CFG, sigma=SIG)


def rollout(env, seed, pick=lambda mask, rng: int(rng.choice(np.flatnonzero(mask)))):
    rng = np.random.default_rng(seed)
    obs, _ = env.reset(seed=seed)
    trace, rewards = [obs], []
    for _ in range(L + 1):
        mask = env.action_masks()
        assert mask.dtype == bool and mask.shape == (len(KC_ORDER),) and mask.any()
        obs, r, term, trunc, info = env.step(pick(mask, rng))
        assert obs.shape == (OBS_DIM,) and env.observation_space.contains(obs)
        trace.append(obs)
        rewards.append(r)
        assert not trunc
        if term:
            return trace, rewards, info
    raise AssertionError("tập không kết thúc trong path_length bước")


# --- môi trường -------------------------------------------------------------------------------
def test_reset_shapes_and_goal_mask():
    env = make_env()
    obs, info = env.reset(seed=0)
    assert obs.shape == (OBS_DIM,) and obs.dtype == np.float32
    goal_part = obs[len(KC_ORDER):2 * len(KC_ORDER)]
    assert {KC_ORDER[i] for i in np.flatnonzero(goal_part)} == set(info["goals"]) and info["goals"]
    assert obs[-1] == 0.0
    assert env.action_space.n == len(KC_ORDER) == 14


@pytest.mark.parametrize("seed", range(10))
def test_episode_terminates_within_path_length_and_reward_only_at_end(seed):
    env = make_env()
    _, rewards, info = rollout(env, seed)
    assert all(r == 0.0 for r in rewards[:-1])
    assert info["n_done"] <= L and len(rewards) <= L
    assert rewards[-1] == pytest.approx(info["e_p_obs"])


def test_mastered_learner_is_skipped_at_reset():
    env_sig0 = KnowLPEnv([{c: 4.9 for c in CRIT}, SCORES[2]], bank(), G, CFG, sigma={c: 0.0 for c in CRIT})
    for s in range(5):
        _, info = env_sig0.reset(seed=s)
        assert info["learner"] == 1                     # người học đã vững không có KC mục tiêu


def test_env_is_deterministic_with_seed():
    a = rollout(make_env(), 3)
    b = rollout(make_env(), 3)
    assert all(np.array_equal(x, y) for x, y in zip(a[0], b[0])) and a[1] == b[1]


def test_masked_action_is_rejected():
    env = make_env()
    env.reset(seed=1)
    bad = np.flatnonzero(~env.action_masks())
    assert len(bad)                                     # luôn có KC không hợp lệ (ngoài mục tiêu, không tiên quyết)
    with pytest.raises(ValueError):
        env.step(int(bad[0]))


def test_action_mask_rules():
    m = {k: 0.9 for k in KCS}
    m["K10"] = 0.3                                      # mục tiêu chưa vững, tiên quyết K3, K4, K9
    m["K9"] = 0.5                                       # tiên quyết yếu (< θ_pre), bản thân có tiên quyết K2 vững
    mask = dict(zip(KC_ORDER, action_mask(m, ["K10"], G, THETA, THETA_PRE)))
    assert not mask["K10"]                              # K9 < θ_pre -> chưa "vững tiên quyết"
    assert mask["K9"] and mask["K3"] and mask["K4"] and mask["K2"]   # tổ tiên của K10, tiên quyết trực tiếp vững
    assert not mask["K12"] and not mask["K1"]           # không liên quan tới mục tiêu
    m["K9"] = 0.7
    assert dict(zip(KC_ORDER, action_mask(m, ["K10"], G, THETA, THETA_PRE)))["K10"]


def test_action_mask_v2_excludes_mastered_prerequisites():
    m = {k: 0.9 for k in KCS}
    m["K10"] = 0.3                                      # mục tiêu chưa vững; tiên quyết K3, K4, K9 (K9 <- K2)
    m["K9"] = 0.5                                       # tiên quyết còn yếu
    v1 = dict(zip(KC_ORDER, action_mask(m, ["K10"], G, THETA, THETA_PRE, "v1")))
    v2 = dict(zip(KC_ORDER, action_mask(m, ["K10"], G, THETA, THETA_PRE, "v2")))
    assert v1["K3"] and v1["K4"] and v1["K2"]          # v1: cả tiên quyết đã vững
    assert v2["K9"] and not v2["K3"] and not v2["K4"] and not v2["K2"]   # v2: chỉ tiên quyết còn yếu
    assert not v2["K10"]                                # K9 < θ_pre nên K10 vẫn chưa được chọn
    m["K9"] = 0.7                                       # K9 đủ vững -> chỉ còn chính mục tiêu
    v2 = action_mask(m, ["K10"], G, THETA, THETA_PRE, "v2")
    assert [k for k, ok in zip(KC_ORDER, v2) if ok] == ["K10"]
    with pytest.raises(ValueError):
        action_mask(m, ["K10"], G, THETA, THETA_PRE, "v3")


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_action_mask_never_empty_while_goals_open_both_versions(version):
    rng = np.random.default_rng(1)
    for _ in range(300):
        m = {k: float(rng.uniform(0.05, 0.95)) for k in KCS}
        goals = [k for k in KCS if rng.random() < 0.4]
        mask = action_mask(m, goals, G, THETA, THETA_PRE, version)
        assert mask.any() == any(m[g] < THETA for g in goals)


def test_action_mask_never_empty_while_goals_open():
    # gốc của chuỗi tiên quyết không có tiên quyết nên luôn hợp lệ -> nhánh dự phòng không cần tới với DAG
    rng = np.random.default_rng(0)
    for _ in range(300):
        m = {k: float(rng.uniform(0.05, 0.95)) for k in KCS}
        goals = [k for k in KCS if rng.random() < 0.4]
        mask = action_mask(m, goals, G, THETA, THETA_PRE)
        assert mask.any() == any(m[g] < THETA for g in goals)


def test_s_rule_triggers_like_next_step():
    st = PathState(goals=["K3"], current="K3")
    st.record("K3", -0.05)
    st.record("K3", -0.05)
    m = {k: 0.4 for k in KCS}
    s_cfg = dict(CFG["planner"], use_s_agent=True)
    seq = [s_detour_kc(st, m, G, THETA, THETA_PRE, s_cfg) for _ in range(CFG["planner"]["detour_len"] + 1)]
    assert seq == ["K4"] * CFG["planner"]["detour_len"] + [None]
    assert s_detour_kc(st, m, G, THETA, THETA_PRE, dict(s_cfg)) is None      # tối đa 1 nhánh / KC
    st2 = PathState(goals=["K3"], current="K3")
    st2.record("K3", -0.05)
    st2.record("K3", -0.05)
    assert s_detour_kc(st2, m, G, THETA, THETA_PRE, dict(s_cfg, use_s_agent=False)) is None


# --- chia người học ------------------------------------------------------------------------------
def test_split_has_no_overlap_and_is_deterministic():
    ids = [str(1000 + i) for i in range(101)] + ["1000"]            # có trùng
    tr, te = split_ids(ids, 0.2, 42)
    assert not set(tr) & set(te)
    assert set(tr) | set(te) == set(ids)
    assert len(te) == round(101 * 0.2)
    assert (tr, te) == split_ids(list(reversed(ids)), 0.2, 42)
    assert te != split_ids(ids, 0.2, 7)[1]


# --- chính sách ppo trong simulate() --------------------------------------------------------------
@pytest.fixture(scope="module")
def tiny_model_path(tmp_path_factory):
    import torch
    from sb3_contrib import MaskablePPO
    torch.set_num_threads(1)
    env = make_env()
    model = MaskablePPO("MlpPolicy", env, n_steps=64, batch_size=32, n_epochs=1, seed=0, device="cpu", verbose=0)
    model.learn(64)
    path = tmp_path_factory.mktemp("ppo") / "tiny.zip"
    model.save(str(path))
    return path


def test_day9_policies_unchanged():
    assert POLICIES == ("random", "fixed", "knowlp_no_s", "knowlp")
    assert POLICIES_RL == POLICIES + ("ppo",)


def test_ppo_policy_plugs_into_simulate(tiny_model_path):
    cfg = dict(CFG, rl=dict(CFG["rl"], model_path=str(tiny_model_path)))
    rows = simulate("ppo", SCORES, bank(), G, cfg, SIG, (5, 10), 0)
    assert len(rows) == len(SCORES) * 2
    assert all(r["n_done"] <= r["steps"] for r in rows)
    assert rows == simulate("ppo", SCORES, bank(), G, cfg, SIG, (5, 10), 0)       # tất định
    base = simulate("knowlp", SCORES, bank(), G, cfg, SIG, (5, 10), 0)
    for a, b in zip(rows, base):                        # cùng người học, cùng nhiễu chẩn đoán (CRN)
        assert a["start_obs"] == b["start_obs"] and a["goal_criteria"] == b["goal_criteria"]


def test_ppo_requires_model():
    with pytest.raises(ValueError):
        simulate("ppo", SCORES, bank(), G, dict(CFG, rl={}), SIG, (5,), 0)
