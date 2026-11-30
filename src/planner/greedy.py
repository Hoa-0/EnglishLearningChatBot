"""KnowLP-G · P-Agent chọn theo lợi ích kỳ vọng (cải tiến cho triển khai; thiết kế: khối `improve` trong settings).

Mỗi bước chọn KC có lợi ích kỳ vọng trên E_p lớn nhất, chỉ dùng những gì planner biết: mastery ước lượng (BKT),
tham số bkt.learn, đồ thị tiên quyết, và quy đổi điểm tiêu chí = 1 + 4·trung bình mastery các KC của nó.
    - lợi ích trực tiếp của KC k: w_k·(1 − m_k)·learn·f_k  (w_k = 1/số KC của tiêu chí nếu k thuộc tiêu chí mục
      tiêu; f_k = prereq_factor khi k còn tiên quyết trực tiếp < θ_pre). Lợi ích giảm dần khi m_k tăng nên planner
      tự xen kẽ các KC thay vì luyện dồn một KC tới θ.
    - tiên quyết yếu p: tính cả phần học thêm của các KC con sau khi p đạt θ_pre, chia cho số bài cần (n_p).
Không dừng ở θ (lộ trình kết thúc khi đủ số bài). Bài chọn bằng D-Agent (`ExerciseBank.pick`).
"""
import random

from src.config import load_kcs
from src.kc.graph import SkillGraph

MAX_STEPS_TO = 50


def criterion_weights(goal_criteria: list[str], kcs: list[dict] | None = None) -> dict[str, float]:
    """w_k = 1/(số KC của tiêu chí) cho KC thuộc tiêu chí mục tiêu; KC khác không có mặt trong dict."""
    kcs = kcs if kcs is not None else load_kcs()
    count: dict[str, int] = {}
    for k in kcs:
        count[k["criterion"]] = count.get(k["criterion"], 0) + 1
    return {k["code"]: 1.0 / count[k["criterion"]] for k in kcs if k["criterion"] in goal_criteria}


def steps_to(m: float, target: float, learn: float) -> int:
    """Số bài kỳ vọng để mastery đạt target theo động học kỳ vọng m ← m + (1 − m)·learn."""
    n = 0
    while m < target and n < MAX_STEPS_TO:
        m += (1 - m) * learn
        n += 1
    return n


def kc_values(m: dict[str, float], weights: dict[str, float], graph: SkillGraph, learn: float,
              theta_pre: float, factor: float, horizon: int) -> dict[str, float]:
    """Giá trị mỗi bước của từng ứng viên (KC thuộc tiêu chí mục tiêu + tiên quyết còn yếu của chúng)."""
    def weak_prereqs(k):
        return [p for p in graph.prereqs(k) if m[p] < theta_pre]

    def direct(k):
        f = factor if weak_prereqs(k) else 1.0
        return weights.get(k, 0.0) * (1 - m[k]) * learn * f

    vals = {k: direct(k) for k in weights}
    n_cand = max(1, len(weights))
    for p in {p for k in weights for p in weak_prereqs(k)}:
        n_p = steps_to(m[p], theta_pre, learn)
        if n_p == 0 or n_p >= horizon:
            vals.setdefault(p, direct(p))
            continue
        unblock = sum(weights[k] * (1 - m[k]) * learn * (1 - factor) * (horizon - n_p) / n_cand
                      for k in weights if weak_prereqs(k) == [p])
        vals[p] = max(vals.get(p, 0.0), (n_p * direct(p) + unblock) / n_p)
    return vals


def choose_kc(m: dict[str, float], weights: dict[str, float], graph: SkillGraph, cfg: dict) -> str:
    g = cfg["improve"]["greedy"]
    vals = kc_values(m, weights, graph, cfg["bkt"]["learn"], cfg["planner"]["theta_pre"],
                     g["prereq_factor"], g["horizon"])
    return max(vals, key=lambda k: (vals[k], -int(k[1:])))


def next_step_g(m: dict[str, float], goal_criteria: list[str], graph: SkillGraph, bank, seen: dict[int, int],
                cfg: dict, rng: random.Random, weights: dict[str, float] | None = None) -> tuple[str, dict, str]:
    """(KC, bài, "P") cho bước kế tiếp; luôn có bước kế tiếp (không dừng ở θ). Tác tử ghi "P" vì KnowLP-G thay
    P-Agent (bảng attempt chỉ nhận P/S/...)."""
    weights = weights if weights is not None else criterion_weights(goal_criteria)
    kc = choose_kc(m, weights, graph, cfg)
    ex = bank.pick(kc, m[kc], seen, rng)
    if ex is None:
        raise RuntimeError(f"Kho không có bài nào cho {kc}")
    return kc, ex, "P"
