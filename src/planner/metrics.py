"""Thước đo tiến bộ E_p (roadmap, mục thuật toán):

    E_p = Σ_{c∈G} (s_c^end − s_c^start) / Σ_{c∈G} (5 − s_c^start)

G = các tiêu chí mục tiêu chọn lúc chẩn đoán. E_p có thể âm (điểm giảm); None khi không có tiêu chí
mục tiêu hoặc không còn chỗ để tăng (mẫu số 0).
"""
MAX_SCORE = 5.0


def e_p(start: dict[str, float], end: dict[str, float], goals: list[str]) -> float | None:
    room = sum(MAX_SCORE - start[c] for c in goals)
    if not goals or room <= 0:
        return None
    return sum(end[c] - start[c] for c in goals) / room
