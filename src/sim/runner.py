"""Chạy một chính sách trên một tập người học giả lập (ngày 9).

Bốn chính sách (roadmap, mục Đánh giá):
    random       mỗi bước một KC mục tiêu chưa vững (theo ước lượng) bất kỳ, bài bất kỳ chưa làm
    fixed        KC mục tiêu theo thứ tự K1 -> K12, giữ KC đến khi ước lượng >= θ; bài chọn bằng D-Agent
    knowlp_no_s  P + D-Agent (ablation)
    knowlp       P + S + D-Agent
Mọi chính sách: cùng người học, cùng nhiễu chẩn đoán và nhiễu đo cuối (common random numbers theo
(seed, người học, mốc)), cùng kho bài, cùng ước lượng BKT, cùng quy tắc dừng (mọi KC mục tiêu >= θ).
"""
import random
from collections import defaultdict

from src.bkt.model import bkt_update
from src.config import load_kcs
from src.kc.graph import SkillGraph
from src.planner.goals import select_goals
from src.planner.metrics import e_p
from src.planner.path import ExerciseBank, PathState, next_step
from src.scoring.mastery import init_mastery
from src.sim.learner import SimLearner

POLICIES = ("random", "fixed", "knowlp_no_s", "knowlp")
# MR2: thêm "ppo" (MaskablePPO đã huấn luyện, src/rl). Tách riêng để scripts/run_sim.py giữ nguyên 4 chính sách
# ngày 9. Mô hình lấy từ cfg["rl"]["model"] (đối tượng đã nạp) hoặc cfg["rl"]["model_path"] (file .zip).
POLICIES_RL = POLICIES + ("ppo",)
# Cải tiến cho triển khai (khối `improve`): KnowLP-G (src/planner/greedy.py) và PPO v3 (src/rl/env_v3.py).
# greedy_nograph: đối chứng của KnowLP-G với đồ thị không có cạnh — cùng lợi ích kỳ vọng nhưng ứng viên chỉ là KC
# thuộc tiêu chí mục tiêu, không có giá trị gián tiếp qua tiên quyết (đo phần đóng góp của cạnh tiên quyết).
POLICIES_IMPROVE = ("random", "fixed", "knowlp", "knowlp_g", "greedy_nograph", "ppo_v3")


def _rng(*parts) -> random.Random:
    return random.Random(":".join(map(str, parts)))


class _Base:
    def __init__(self, goals, graph, bank, cfg):
        self.goals, self.graph, self.bank, self.cfg = goals, graph, bank, cfg
        self.theta = cfg["mastery"]["theta"]
        self.min_correct = int(cfg["mastery"].get("min_correct", 0))
        self.seen: dict[int, int] = {}
        self.correct: dict[str, int] = defaultdict(int)     # câu đúng theo KC (người học giả không xin gợi ý)

    def open_goals(self, m):
        return [g for g in self.goals if m[g] < self.theta or self.correct[g] < self.min_correct]

    def observe(self, kc, ex, gain, tick):
        self.seen[ex["id"]] = tick


class FixedPolicy(_Base):
    def next(self, m, rng):
        open_ = sorted(self.open_goals(m), key=lambda k: int(k[1:]))
        if not open_:
            return None
        kc = open_[0]
        return kc, self.bank.pick(kc, m[kc], self.seen, rng), "fixed"


class RandomPolicy(_Base):
    def next(self, m, rng):
        open_ = self.open_goals(m)
        if not open_:
            return None
        kc = rng.choice(open_)
        pool = self.bank.candidates(kc)
        for _ in range(50):
            ex = pool[rng.randrange(len(pool))]
            if ex["id"] not in self.seen:
                return kc, ex, "random"
        unseen = [e for e in pool if e["id"] not in self.seen]
        return kc, (rng.choice(unseen) if unseen else rng.choice(pool)), "random"


class KnowLPPolicy(_Base):
    def __init__(self, goals, graph, bank, cfg, use_s: bool):
        super().__init__(goals, graph, bank, cfg)
        self.state = PathState(goals=list(goals), min_correct=self.min_correct)
        self.state.seen = self.seen
        self.state.correct = self.correct
        self.p = dict(cfg["planner"], use_s_agent=use_s)

    def next(self, m, rng):
        return next_step(self.state, m, self.graph, self.bank, self.theta, self.p["theta_pre"], rng, s_cfg=self.p)

    def observe(self, kc, ex, gain, tick):
        super().observe(kc, ex, gain, tick)
        self.state.record(kc, gain)


class KnowLPGPolicy(_Base):
    """KnowLP-G: lợi ích kỳ vọng, không dừng ở θ (luôn có bước kế tiếp)."""

    def __init__(self, goals, graph, bank, cfg, crit):
        super().__init__(goals, graph, bank, cfg)
        from src.planner.greedy import criterion_weights
        self.weights = criterion_weights(crit)

    def next(self, m, rng):
        from src.planner.greedy import next_step_g
        return next_step_g(m, [], self.graph, self.bank, self.seen, self.cfg, rng, weights=self.weights)


def make_policy(name, goals, graph, bank, cfg, crit=None):
    if name == "random":
        return RandomPolicy(goals, graph, bank, cfg)
    if name == "fixed":
        return FixedPolicy(goals, graph, bank, cfg)
    if name in ("knowlp", "knowlp_no_s"):
        return KnowLPPolicy(goals, graph, bank, cfg, use_s=(name == "knowlp"))
    if name == "knowlp_g":
        return KnowLPGPolicy(goals, graph, bank, cfg, crit or [])
    if name == "greedy_nograph":      # planner không thấy cạnh nào; người học giả vẫn theo đồ thị thật
        return KnowLPGPolicy(goals, SkillGraph(edges={"prerequisite": [], "similar": []}), bank, cfg, crit or [])
    if name == "ppo_v3":
        from src.rl.env import load_model
        from src.rl.env_v3 import PPOPolicyV3
        v3 = cfg.get("ppo_v3_model")
        if v3 is None:
            raise ValueError("Chính sách ppo_v3 cần cfg['ppo_v3_model'] (mô hình đã nạp)")
        return PPOPolicyV3(goals, graph, bank, cfg, crit or [], v3 if not isinstance(v3, str) else load_model(v3))
    if name == "ppo":
        from src.rl.env import PPOPolicy, load_model     # nạp muộn: run_sim.py không cần torch
        rl = cfg.get("rl") or {}
        model = rl.get("model")
        if model is None:
            if not rl.get("model_path"):
                raise ValueError("Chính sách ppo cần cfg['rl']['model'] hoặc cfg['rl']['model_path']")
            model = load_model(str(rl["model_path"]))
        return PPOPolicy(goals, graph, bank, cfg, model)
    raise ValueError(f"Chính sách lạ: {name}")


def review_step(pol, pool, m, bank, rng):
    """MR5 · quy tắc tiếp tục "ôn chung" (budget.continue_rule), giống nhau cho mọi chính sách: KC có ước lượng
    thấp nhất trong `pool` (KC mục tiêu; không có thì KC của các tiêu chí mục tiêu), hòa: mã KC; bài chọn bằng
    D-Agent trên các bài chính sách đã làm."""
    kc = min(pool, key=lambda g: (m[g], int(g[1:])))
    ex = bank.pick(kc, m[kc], pol.seen, rng)
    if ex is None:
        raise RuntimeError(f"Kho không có bài nào cho {kc}")
    return kc, ex, "R"


def simulate(policy: str, score_list: list[dict], bank: ExerciseBank, graph: SkillGraph, cfg: dict,
             sigma: dict[str, float], steps, seed: int, budget: bool = False) -> list[dict]:
    """Một dòng cho mỗi (người học, mốc số bước). E_p tính trên tiêu chí mục tiêu chọn từ điểm chẩn đoán quan sát.
    budget=False: như ngày 9 (dừng khi mọi KC mục tiêu >= θ). budget=True (MR5): không dừng — khi chính sách
    không còn gì để làm thì dùng `review_step`, nên mỗi mốc N có đúng N bài."""
    checkpoints, kmax = set(steps), max(steps)
    kcs_all = load_kcs() if budget else None
    rows = []
    for i, scores in enumerate(score_list):
        sl = SimLearner(scores, _rng(seed, i, "init"), graph, cfg)
        true_start = sl.true_scores()
        obs_start = sl.observed(sigma, _rng(seed, i, "start"))
        m = init_mastery(obs_start, settings=cfg)
        crit, goals = select_goals(obs_start, m, settings=cfg, correct={})   # chưa làm câu nào
        pol = make_policy(policy, goals, graph, bank, cfg, crit=crit)
        r_choice, r_answer = _rng(seed, i, "choice"), _rng(seed, i, "answer")
        if budget:     # nhóm KC cho bước ôn: KC mục tiêu; không có thì KC thuộc tiêu chí mục tiêu
            pool = goals or [k["code"] for k in kcs_all if k["criterion"] in crit]
        n_done = n_s = n_r = 0
        stopped = False
        for t in range(1, kmax + 1):
            nxt = None if stopped else pol.next(m, r_choice)
            if nxt is None and budget:
                nxt = review_step(pol, pool, m, bank, r_choice)
                n_r += 1
            if nxt is None:
                stopped = True
            else:
                kc, ex, agent = nxt
                correct = r_answer.random() < sl.p_correct(kc, ex["type"])
                before = m[kc]
                m[kc] = bkt_update(before, correct, ex["type"], cfg["bkt"])
                sl.practice(kc)
                if hasattr(pol, "correct"):        # chính sách PPO cũ không theo dõi câu đúng
                    pol.correct[kc] += correct
                n_done += 1
                n_s += agent == "S"
                pol.observe(kc, ex, m[kc] - before, n_done)
            if t in checkpoints:
                true_end = sl.true_scores()
                obs_end = sl.observed(sigma, _rng(seed, i, "end", t))
                row = {"seed": seed, "policy": policy, "learner": i, "steps": t, "n_done": n_done,
                       "n_s": n_s}
                if budget:
                    row["n_review"] = n_r
                rows.append({**row, "n_goal_kc": len(goals), "goal_criteria": ",".join(crit),
                             "start_obs": obs_start, "e_p_obs": e_p(obs_start, obs_end, crit),
                             "e_p_true": e_p(true_start, true_end, crit)})
    return rows
