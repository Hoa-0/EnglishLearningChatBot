"""Chọn mục tiêu của lộ trình từ 6 điểm DeBERTa và mastery (ngày 6, bước 2).

Tiêu chí mục tiêu: điểm < goals.score_threshold (3.0); nếu không có, lấy goals.fallback_lowest (2) tiêu chí
thấp nhất. KC mục tiêu: KC thuộc các tiêu chí đó chưa vững — mastery < θ hoặc chưa đủ mastery.min_correct câu đúng
không gợi ý (`correct`: số câu theo KC; None = chỉ xét θ, dùng cho môi trường RL cũ).
"""
from src.bkt.evidence import is_mastered
from src.config import load_criteria, load_kcs, load_settings


def select_goals(scores: dict[str, float], mastery: dict[str, float],
                 kcs: list[dict] | None = None, settings: dict | None = None, *,
                 correct: dict[str, int] | None) -> tuple[list[str], list[str]]:
    kcs = kcs if kcs is not None else load_kcs()
    cfg = settings if settings is not None else load_settings()
    crit_order = load_criteria()
    theta = cfg["mastery"]["theta"]
    g = cfg["goals"]

    low = [c for c in crit_order if scores[c] < g["score_threshold"]]
    if not low:
        ranked = sorted(crit_order, key=lambda c: (scores[c], crit_order.index(c)))
        low = sorted(ranked[:g["fallback_lowest"]], key=crit_order.index)
    if correct is None:
        goal_kcs = [k["code"] for k in kcs if k["criterion"] in low and mastery[k["code"]] < theta]
    else:
        goal_kcs = [k["code"] for k in kcs if k["criterion"] in low
                    and not is_mastered(mastery[k["code"]], correct.get(k["code"], 0), cfg)]
    return low, goal_kcs
