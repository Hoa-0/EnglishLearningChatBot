"""PPO v3 · môi trường ngân sách cho P-Agent học (thiết kế: improve.ppo_v3 trong settings.yaml).

Khác MR2 (src/rl/env.py):
    - không dừng ở θ; độ dài tập ngẫu nhiên đều trong [min_len, max_len] và KHÔNG nằm trong quan sát, nên chính sách
      dừng ở N bất kỳ vẫn trong phân phối huấn luyện;
    - quan sát (3·số KC; 36 khi 12 KC — models/ppo_v3 huấn luyện trước MR3): mastery ước lượng + cờ "thuộc tiêu chí mục tiêu" + 12 số lần đã luyện c/(c + 3);
    - mặt nạ: KC thuộc tiêu chí mục tiêu + tiên quyết (trực tiếp/gián tiếp) còn yếu (< θ_pre) của chúng;
    - phần thưởng: shaping theo thế năng Φ = E_p ước lượng (điểm tiêu chí tính từ mastery ước lượng so với điểm chẩn
      đoán ban đầu), Φ(trạng thái cuối) = 0, cộng E_p quan sát ở bước cuối — tổng = E_p quan sát − Φ(đầu), nên chính
      sách tối ưu không đổi; không dùng mastery ẩn.
D-Agent chọn bài như mọi chính sách; không có S-Agent.
"""
import random
from statistics import mean

import gymnasium as gym
import networkx as nx
import numpy as np
from gymnasium import spaces

from src.bkt.model import bkt_update
from src.config import load_criteria, load_kcs
from src.kc.graph import SkillGraph
from src.planner.goals import select_goals
from src.planner.greedy import criterion_weights
from src.planner.metrics import e_p
from src.planner.path import ExerciseBank
from src.scoring.mastery import init_mastery
from src.sim.learner import SimLearner

KCS = load_kcs()
KC_ORDER = [k["code"] for k in KCS]
BY_CRIT = {c: [k["code"] for k in KCS if k["criterion"] == c] for c in load_criteria()}
OBS_DIM_V3 = 3 * len(KC_ORDER)


def observation_v3(m: dict[str, float], in_crit: set[str], counts: dict[str, int]) -> np.ndarray:
    vec = ([m[k] for k in KC_ORDER] + [1.0 if k in in_crit else 0.0 for k in KC_ORDER]
           + [counts.get(k, 0) / (counts.get(k, 0) + 3) for k in KC_ORDER])
    return np.asarray(vec, dtype=np.float32)


def action_mask_v3(m: dict[str, float], in_crit: set[str], graph: SkillGraph, theta_pre: float) -> np.ndarray:
    cand = set(in_crit)
    for k in in_crit:
        cand |= {p for p in nx.ancestors(graph.prereq, k) if m[p] < theta_pre}
    return np.asarray([k in cand for k in KC_ORDER], dtype=bool)


def potential(m: dict[str, float], obs_start: dict[str, float], crit: list[str]) -> float:
    """E_p ước lượng: điểm tiêu chí từ mastery ước lượng (1 + 4·trung bình) so với điểm chẩn đoán ban đầu."""
    num = sum(1 + 4 * mean(m[k] for k in BY_CRIT[c]) - obs_start[c] for c in crit)
    room = sum(5.0 - obs_start[c] for c in crit)
    return num / room if room > 0 else 0.0


class KnowLPEnvV3(gym.Env):
    metadata = {"render_modes": []}

    def __init__(self, score_list: list[dict], bank: ExerciseBank, graph: SkillGraph, cfg: dict,
                 sigma: dict[str, float] | None = None):
        super().__init__()
        if not score_list:
            raise ValueError("Cần ít nhất một người học")
        self.scores, self.bank, self.graph, self.cfg = score_list, bank, graph, cfg
        self.sigma = sigma if sigma is not None else cfg["scoring"]["eval"]["rmse_200w"]
        self.theta_pre = cfg["planner"]["theta_pre"]
        v3 = cfg["improve"]["ppo_v3"]
        self.min_len, self.max_len = v3["min_len"], v3["max_len"]
        self.observation_space = spaces.Box(0.0, 1.0, shape=(OBS_DIM_V3,), dtype=np.float32)
        self.action_space = spaces.Discrete(len(KC_ORDER))

    def _obs(self):
        return observation_v3(self.m, self.in_crit, self.counts)

    def action_masks(self) -> np.ndarray:
        return action_mask_v3(self.m, self.in_crit, self.graph, self.theta_pre)

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        idx = int(self.np_random.integers(len(self.scores)))
        base = int(self.np_random.integers(2 ** 62))
        self.length = int(self.np_random.integers(self.min_len, self.max_len + 1))
        r = {t: random.Random(f"{base}:{t}") for t in ("init", "start", "choice", "answer", "end")}
        sl = SimLearner(self.scores[idx], r["init"], self.graph, self.cfg)
        obs_start = sl.observed(self.sigma, r["start"])
        m = init_mastery(obs_start, settings=self.cfg)
        crit, _ = select_goals(obs_start, m, settings=self.cfg, correct=None)       # chỉ cần tiêu chí
        self.rngs, self.sl, self.obs_start, self.true_start = r, sl, obs_start, sl.true_scores()
        self.crit, self.m = crit, m
        self.in_crit = set(criterion_weights(crit))
        self.counts: dict[str, int] = {}
        self.seen: dict[int, int] = {}
        self.n_done = 0
        self.phi = potential(m, obs_start, crit)
        return self._obs(), {"learner": idx, "length": self.length}

    def step(self, action):
        kc = KC_ORDER[int(action)]
        if not self.action_masks()[int(action)]:
            raise ValueError(f"Hành động bị mặt nạ chặn: {kc}")
        ex = self.bank.pick(kc, self.m[kc], self.seen, self.rngs["choice"])
        if ex is None:
            raise RuntimeError(f"Kho không có bài nào cho {kc}")
        correct = self.rngs["answer"].random() < self.sl.p_correct(kc, ex["type"])
        self.m[kc] = bkt_update(self.m[kc], correct, ex["type"], self.cfg["bkt"])
        self.sl.practice(kc)
        self.n_done += 1
        self.seen[ex["id"]] = self.n_done
        self.counts[kc] = self.counts.get(kc, 0) + 1
        done = self.n_done >= self.length
        info = {"n_done": self.n_done}
        if done:
            ep = e_p(self.obs_start, self.sl.observed(self.sigma, self.rngs["end"]), self.crit)
            reward = (float(ep) if ep is not None else 0.0) - self.phi          # Φ(cuối) = 0
            info.update(e_p_obs=ep, e_p_true=e_p(self.true_start, self.sl.true_scores(), self.crit))
        else:
            phi = potential(self.m, self.obs_start, self.crit)
            reward, self.phi = phi - self.phi, phi
        return self._obs(), reward, done, False, info


class PPOPolicyV3:
    """Giao diện như các chính sách trong src.sim.runner: next(m, rng) -> (KC, bài, "P"); không bao giờ dừng."""

    def __init__(self, goals, graph, bank, cfg, crit, model):
        self.goals, self.graph, self.bank, self.cfg, self.model = goals, graph, bank, cfg, model
        self.theta_pre = cfg["planner"]["theta_pre"]
        self.in_crit = set(criterion_weights(crit))
        self.counts: dict[str, int] = {}
        self.seen: dict[int, int] = {}

    def next(self, m, rng):
        obs = observation_v3(m, self.in_crit, self.counts)
        mask = action_mask_v3(m, self.in_crit, self.graph, self.theta_pre)
        a, _ = self.model.predict(obs, action_masks=mask, deterministic=True)
        kc = KC_ORDER[int(a)]
        ex = self.bank.pick(kc, m[kc], self.seen, rng)
        if ex is None:
            raise RuntimeError(f"Kho không có bài nào cho {kc}")
        return kc, ex, "P"

    def observe(self, kc, ex, gain, tick):
        self.seen[ex["id"]] = tick
        self.counts[kc] = self.counts.get(kc, 0) + 1
