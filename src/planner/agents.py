"""P-Agent (lần ngược theo tiên quyết) và D-Agent (chọn bài theo độ khó) — ngày 6."""
import random

from src.kc.graph import SkillGraph


def start_node(goal: str, mastery: dict[str, float], graph: SkillGraph, theta_pre: float) -> str:
    """Từ KC mục tiêu, lần ngược qua các tiên quyết chưa đủ vững (m < θ_pre), mỗi bước đi theo nhánh có
    chuỗi tiên quyết dài nhất; dừng ở KC không còn tiên quyết yếu. Hòa thì lấy KC mastery thấp hơn."""
    node = goal
    while True:
        weak = [p for p in graph.prereqs(node) if mastery[p] < theta_pre]
        if not weak:
            return node
        node = max(weak, key=lambda p: (graph.chain_length(p), -mastery[p], p))


def pick_exercise(candidates: list[dict], mk: float, seen: dict[int, int],
                  rng: random.Random) -> dict | None:
    """D-Agent: bài chưa làm có |độ khó − mastery| nhỏ nhất (hòa: chọn ngẫu nhiên có seed);
    nếu đã làm hết thì lấy bài làm lâu nhất. `seen`: id bài -> thứ tự lần làm gần nhất (lớn = gần đây)."""
    if not candidates:
        return None
    unseen = [c for c in candidates if c["id"] not in seen]
    if not unseen:
        return min(candidates, key=lambda c: seen[c["id"]])
    best = min(abs(c["difficulty"] - mk) for c in unseen)
    ties = [c for c in unseen if abs(c["difficulty"] - mk) - best < 1e-9]
    return rng.choice(ties)
