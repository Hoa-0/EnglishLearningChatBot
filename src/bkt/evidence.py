"""Bằng chứng làm bài cho điều kiện "vững" của KC viết.

KC vững khi mastery >= mastery.theta VÀ đã có ít nhất mastery.min_correct câu đúng không dùng gợi ý (mọi loại lượt
làm bài: chặng, luyện thêm, ôn, kiểm tra đầu vào). Mastery khởi tạo từ bài viết không phải câu trả lời nên không tính.
"""
import sqlite3


def min_correct(cfg: dict) -> int:
    return int(cfg["mastery"].get("min_correct", 0))


def is_mastered(p: float, n_correct: int, cfg: dict) -> bool:
    return p >= cfg["mastery"]["theta"] and n_correct >= min_correct(cfg)


def correct_counts(con: sqlite3.Connection, user_id: str) -> dict[str, int]:
    """Số câu đúng không gợi ý theo KC của người học (KC chưa có câu nào thì không có khóa)."""
    return {r[0]: r[1] for r in con.execute(
        "SELECT e.kc, COUNT(*) FROM attempt a JOIN exercise e ON e.id = a.exercise_id "
        "WHERE a.user_id = ? AND a.correct = 1 AND a.hinted = 0 GROUP BY e.kc", (user_id,))}
