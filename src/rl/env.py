"""MR2 · Môi trường Gymnasium cho P-Agent học bằng PPO (thiết kế chốt trong settings.yaml, khối `rl`).

Một tập (episode) = một lộ trình của một người học giả lập (SimLearner, ngày 9):
    - đầu tập: lấy một người học trong `score_list`, chẩn đoán có nhiễu (σ), init_mastery, select_goals — đúng
      như `simulate()`; người học không có KC mục tiêu nào chưa vững thì lấy người khác (không có gì để chọn);
    - quan sát (2·số KC + 1 số; 25 khi 12 KC, mô hình models/ppo* huấn luyện với 12 KC trước MR3): mastery ƯỚC LƯỢNG (BKT của planner) + mặt nạ 12 KC mục tiêu (1 = thuộc tập mục tiêu
      chọn lúc chẩn đoán) + tỉ lệ bước đã dùng (n_done / path_length);
    - hành động: 1 trong 12 KC (thay cho lựa chọn KC của P-Agent), mặt nạ theo `action_mask`;
    - D-Agent (`ExerciseBank.pick`) chọn bài; quy tắc S (tau, stuck_window, detour_len) chạy bên trong môi trường
      như `next_step`: các bài S được làm tự động, không hỏi tác tử;
    - dừng khi đủ path_length bài hoặc mọi KC mục tiêu ước lượng >= θ; phần thưởng = E_p quan sát
      (σ = scoring.eval.rmse_200w) ở bước cuối, 0 ở các bước giữa.

`PPOPolicy` dùng CÙNG các hàm `observation`, `action_mask`, `s_detour_kc` để chạy mô hình đã huấn luyện trong
`src.sim.runner.simulate()` (chính sách "ppo"), nên đánh giá PPO đi qua đúng giao thức của 4 chính sách ngày 9.
"""
import random
from functools import lru_cache

import gymnasium as gym
import networkx as nx
import numpy as np
from gymnasium import spaces

from src.bkt.model import bkt_update
from src.config import load_criteria, load_kcs
from src.kc.graph import SkillGraph
from src.planner.goals import select_goals
from src.planner.metrics import e_p
from src.planner.path import ExerciseBank, PathState
from src.scoring.mastery import init_mastery
from src.sim.learner import SimLearner

KC_ORDER = [k["code"] for k in load_kcs()]          # thứ tự hành động = thứ tự trong kc.yaml (K1..K12)
OBS_DIM = 2 * len(KC_ORDER) + 1
MAX_RESAMPLE = 1000                                  # số lần lấy lại người học không có KC mục tiêu


# --- các hàm dùng chung cho môi trường và PPOPolicy ---------------------------------------------
def observation(m: dict[str, float], goals: list[str], n_done: int, path_length: int) -> np.ndarray:
    g = set(goals)
    vec = [m[k] for k in KC_ORDER] + [1.0 if k in g else 0.0 for k in KC_ORDER]
    vec.append(min(1.0, n_done / path_length))
    return np.asarray(vec, dtype=np.float32)


def action_mask(m: dict[str, float], goals: list[str], graph: SkillGraph, theta: float,
                theta_pre: float, version: str = "v1") -> np.ndarray:
    """KC hợp lệ: (KC mục tiêu chưa vững < θ, hoặc tiên quyết trực tiếp/gián tiếp của một KC mục tiêu chưa vững)
    VÀ mọi tiên quyết trực tiếp của KC đó >= θ_pre. Không còn KC nào thì cho phép mọi KC mục tiêu chưa vững.
    version "v2" (rl.mask): tiên quyết chỉ hợp lệ khi bản thân còn yếu (< θ_pre) — v1 cho cả tiên quyết đã vững."""
    if version not in ("v1", "v2"):
        raise ValueError(f"rl.mask lạ: {version}")
    open_ = [g for g in goals if m[g] < theta]
    cand = set(open_)
    for g in open_:
        anc = nx.ancestors(graph.prereq, g)
        cand |= anc if version == "v1" else {p for p in anc if m[p] < theta_pre}
    ok = [k in cand and all(m[p] >= theta_pre for p in graph.prereqs(k)) for k in KC_ORDER]
    if not any(ok):
        ok = [k in open_ for k in KC_ORDER]
    return np.asarray(ok, dtype=bool)


def s_detour_kc(state: PathState, m: dict[str, float], graph: SkillGraph, theta: float, theta_pre: float,
                s_cfg: dict) -> str | None:
    """Quy tắc S, chép đúng điều kiện trong `next_step`: KC hiện tại của P (state.current) chưa đủ (mục tiêu: θ,
    khác: θ_pre), chưa dùng nhánh S, tắc stuck_window lần (< τ) -> chèn detour_len bài của KC tương đồng mastery
    thấp nhất. Trả về KC của bước S kế tiếp, hoặc None nếu bước này thuộc P. Nơi gọi đã kiểm còn KC mục tiêu mở."""
    k = state.current
    if (not state.detour and s_cfg.get("use_s_agent") and k is not None
            and m[k] < (theta if k in state.goals else theta_pre) and k not in state.s_used
            and state.stuck(k, s_cfg["tau"], s_cfg["stuck_window"])):
        sims = sorted(graph.similar(k), key=lambda j: (m[j], j))
        if sims:
            state.s_used.add(k)
            state.detour = [sims[0]] * s_cfg["detour_len"]
    return state.detour.pop(0) if state.detour else None


def split_ids(ids, test_fraction: float, seed: int) -> tuple[list, list]:
    """Chia mã bài viết thành (huấn luyện, kiểm tra), không trùng; tất định theo seed."""
    uniq = sorted(set(ids))
    perm = np.random.default_rng(seed).permutation(len(uniq))
    n_test = int(round(len(uniq) * test_fraction))
    test = sorted(uniq[i] for i in perm[:n_test])
    train = sorted(uniq[i] for i in perm[n_test:])
    return train, test


@lru_cache(maxsize=16)
def load_model(path: str):
    from sb3_contrib import MaskablePPO
    return MaskablePPO.load(path, device="cpu")


# --- môi trường --------------------------------------------------------------------------------
class KnowLPEnv(gym.Env):
    metadata = {"render_modes": []}

    def __init__(self, score_list: list[dict], bank: ExerciseBank, graph: SkillGraph, cfg: dict,
                 sigma: dict[str, float] | None = None):
        super().__init__()
        if not score_list:
            raise ValueError("Cần ít nhất một người học")
        self.scores, self.bank, self.graph, self.cfg = score_list, bank, graph, cfg
        self.sigma = sigma if sigma is not None else cfg["scoring"]["eval"]["rmse_200w"]
        missing = set(load_criteria()) - set(self.sigma)
        if missing:
            raise ValueError(f"Thiếu σ cho tiêu chí: {sorted(missing)}")
        self.theta = cfg["mastery"]["theta"]
        self.theta_pre = cfg["planner"]["theta_pre"]
        self.L = cfg["planner"]["path_length"]
        self.s_cfg = cfg["planner"]
        self.mask_version = (cfg.get("rl") or {}).get("mask", "v1")
        self.observation_space = spaces.Box(0.0, 1.0, shape=(OBS_DIM,), dtype=np.float32)
        self.action_space = spaces.Discrete(len(KC_ORDER))

    # -- trạng thái -----------------------------------------------------------
    def _obs(self) -> np.ndarray:
        return observation(self.m, self.goals, self.n_done, self.L)

    def action_masks(self) -> np.ndarray:
        return action_mask(self.m, self.goals, self.graph, self.theta, self.theta_pre, self.mask_version)

    def _finished(self) -> bool:
        return self.n_done >= self.L or not self.state.open_goals(self.m, self.theta)

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        for _ in range(MAX_RESAMPLE):
            idx = int(self.np_random.integers(len(self.scores)))
            base = int(self.np_random.integers(2 ** 62))
            r = {t: random.Random(f"{base}:{t}") for t in ("init", "start", "choice", "answer", "end")}
            sl = SimLearner(self.scores[idx], r["init"], self.graph, self.cfg)
            obs_start = sl.observed(self.sigma, r["start"])
            m = init_mastery(obs_start, settings=self.cfg)
            crit, goals = select_goals(obs_start, m, settings=self.cfg, correct=None)   # môi trường cũ: chỉ xét θ
            if goals:
                break
        else:
            raise RuntimeError("Không người học nào có KC mục tiêu chưa vững")
        self.learner_idx, self.rngs, self.sl = idx, r, sl
        self.obs_start, self.true_start, self.crit, self.goals, self.m = obs_start, sl.true_scores(), crit, goals, m
        self.state = PathState(goals=list(goals))
        self.n_done = self.n_s = 0
        return self._obs(), {"learner": idx, "goals": list(goals)}

    def _practice(self, kc: str, agent: str) -> None:
        ex = self.bank.pick(kc, self.m[kc], self.state.seen, self.rngs["choice"])
        if ex is None:
            raise RuntimeError(f"Kho không có bài nào cho {kc}")
        correct = self.rngs["answer"].random() < self.sl.p_correct(kc, ex["type"])
        before = self.m[kc]
        self.m[kc] = bkt_update(before, correct, ex["type"], self.cfg["bkt"])
        self.sl.practice(kc)
        self.n_done += 1
        self.n_s += agent == "S"
        self.state.seen[ex["id"]] = self.n_done
        self.state.record(kc, self.m[kc] - before)

    def step(self, action):
        a = int(action)
        if not self.action_masks()[a]:
            raise ValueError(f"Hành động bị mặt nạ chặn: {KC_ORDER[a]}")
        kc = KC_ORDER[a]
        self.state.current = kc
        self._practice(kc, "P")
        while not self._finished():                  # các bước S chạy tự động cho tới lượt P kế tiếp
            s_kc = s_detour_kc(self.state, self.m, self.graph, self.theta, self.theta_pre, self.s_cfg)
            if s_kc is None:
                break
            self._practice(s_kc, "S")
        done = self._finished()
        reward, info = 0.0, {"n_done": self.n_done, "n_s": self.n_s}
        if done:
            obs_end = self.sl.observed(self.sigma, self.rngs["end"])
            ep = e_p(self.obs_start, obs_end, self.crit)
            ep_true = e_p(self.true_start, self.sl.true_scores(), self.crit)
            reward = float(ep) if ep is not None else 0.0
            info.update(e_p_obs=ep, e_p_true=ep_true)
        return self._obs(), reward, done, False, info


# --- chính sách "ppo" cho simulate() -----------------------------------------------------------
class PPOPolicy:
    """Cùng giao diện với các chính sách trong src.sim.runner: next(m, rng) -> (KC, bài, tác tử) | None."""

    def __init__(self, goals, graph, bank, cfg, model):
        self.goals, self.graph, self.bank, self.cfg, self.model = goals, graph, bank, cfg, model
        self.theta = cfg["mastery"]["theta"]
        self.theta_pre = cfg["planner"]["theta_pre"]
        self.L = cfg["planner"]["path_length"]
        self.s_cfg = cfg["planner"]
        self.mask_version = (cfg.get("rl") or {}).get("mask", "v1")
        self.state = PathState(goals=list(goals))
        self.seen = self.state.seen
        self.n_done = 0

    def next(self, m, rng):
        if not self.state.open_goals(m, self.theta):
            return None
        kc, agent = s_detour_kc(self.state, m, self.graph, self.theta, self.theta_pre, self.s_cfg), "S"
        if kc is None:
            obs = observation(m, self.goals, self.n_done, self.L)
            mask = action_mask(m, self.goals, self.graph, self.theta, self.theta_pre, self.mask_version)
            a, _ = self.model.predict(obs, action_masks=mask, deterministic=True)
            kc, agent = KC_ORDER[int(a)], "P"
            self.state.current = kc
        ex = self.bank.pick(kc, m[kc], self.seen, rng)
        if ex is None:
            raise RuntimeError(f"Kho không có bài nào cho {kc}")
        return kc, ex, agent

    def observe(self, kc, ex, gain, tick):
        self.seen[ex["id"]] = tick
        self.state.record(kc, gain)
        self.n_done = tick
