"""Người học giả lập (ngày 9): mastery ẩn cho mọi KC (14 sau MR3), trả lời và học theo BKT, thêm hai quy tắc từ đồ thị.

- Khởi tạo: h_k = (s_c − 1)/4 + nhiễu Gauss nhỏ giữa các KC cùng tiêu chí, kẹp [init_min, init_max].
- Trả lời: P(đúng) = h(1 − slip') + (1 − h)·guess(dạng bài); slip' = slip + phần nhầm lẫn của KC khi còn KC
  tương đồng chưa vững (h < θ). Phần nhầm lẫn bắt đầu bằng confusion_slip và giảm confusion_decay sau mỗi bài
  của KC tương đồng ("luyện so sánh").
- Học (BKT chuẩn, sau mọi lần làm): h ← h + (1 − h)·learn·(prereq_learn_factor nếu có tiên quyết h < θ).
- Điểm: s_c = 1 + 4·trung bình h của các KC thuộc c; điểm quan sát cộng nhiễu Gauss σ_c, kẹp [1, 5].
θ ở đây là mastery.theta (0.75), độc lập với θ_pre của planner. Độ khó bài không ảnh hưởng (như roadmap).
`sim.learner_bkt` (tùy chọn) = learn/slip riêng theo KC cho NGƯỜI HỌC GIẢ (ước lượng từ dữ liệu thật SLAM, khối
`bkt_estimated`); planner vẫn dùng tham số đặt tay. KC không có trong đó dùng bkt.learn/bkt.slip; guess vẫn theo dạng bài.
"""
import random
from statistics import mean

from src.bkt.model import guess_for
from src.config import load_criteria, load_kcs
from src.kc.graph import SkillGraph


def learner_bkt_from(block: dict | None) -> dict[str, dict]:
    """Khối bkt_estimated → {KC: {learn, slip}} cho người học giả."""
    return {kc: {"learn": float(v["learn"]), "slip": float(v["slip"])} for kc, v in (block or {}).items()}


class SimLearner:
    def __init__(self, scores: dict[str, float], rng: random.Random, graph: SkillGraph, cfg: dict,
                 sim_cfg: dict | None = None):
        self.graph, self.cfg = graph, cfg
        self.sc = sim_cfg or cfg["sim"]
        self.theta = cfg["mastery"]["theta"]
        self.bkt = cfg["bkt"]
        self.kc_bkt = self.sc.get("learner_bkt") or {}
        lo, hi = cfg["mastery"]["init_min"], cfg["mastery"]["init_max"]
        kcs = load_kcs()
        self.by_crit = {c: [k["code"] for k in kcs if k["criterion"] == c] for c in load_criteria()}
        noise = self.sc["init_kc_noise"]
        self.h = {k["code"]: min(hi, max(lo, (scores[k["criterion"]] - 1) / 4 + rng.gauss(0.0, noise)))
                  for k in kcs}
        self.confusion = {k: (self.sc["confusion_slip"] if self._similar_unmastered(k) else 0.0) for k in self.h}

    def _similar_unmastered(self, kc: str) -> bool:
        return any(self.h[j] < self.theta for j in self.graph.similar(kc))

    def p_correct(self, kc: str, kind: str) -> float:
        base = self.kc_bkt.get(kc, {}).get("slip", self.bkt["slip"])
        slip = base + (self.confusion[kc] if self._similar_unmastered(kc) else 0.0)
        h = self.h[kc]
        return h * (1 - slip) + (1 - h) * guess_for(kind, self.bkt)

    def answer(self, kc: str, kind: str, rng: random.Random) -> bool:
        return rng.random() < self.p_correct(kc, kind)

    def practice(self, kc: str) -> None:
        factor = (self.sc["prereq_learn_factor"]
                  if any(self.h[p] < self.theta for p in self.graph.prereqs(kc)) else 1.0)
        self.h[kc] += (1 - self.h[kc]) * self.kc_bkt.get(kc, {}).get("learn", self.bkt["learn"]) * factor
        for j in self.graph.similar(kc):                  # luyện KC này là luyện so sánh cho KC tương đồng
            self.confusion[j] = max(0.0, self.confusion[j] - self.sc["confusion_decay"])

    def true_scores(self) -> dict[str, float]:
        return {c: 1 + 4 * mean(self.h[k] for k in ks) for c, ks in self.by_crit.items()}

    def observed(self, sigma: dict[str, float], rng: random.Random) -> dict[str, float]:
        return {c: min(5.0, max(1.0, s + rng.gauss(0.0, sigma[c]))) for c, s in self.true_scores().items()}
