"""Thống kê theo điểm ngữ pháp từ mọi lượt làm bài (chặng, luyện thêm, kiểm tra đầu vào, ôn) của người học."""
import sqlite3
from collections import defaultdict


def point_stats(con: sqlite3.Connection, user_id: str, recent: int) -> dict[str, dict]:
    by: dict[str, list[int]] = defaultdict(list)
    for point, correct in con.execute(
            "SELECT p.point, a.correct FROM attempt a JOIN exercise_point p ON p.exercise_id = a.exercise_id "
            "WHERE a.user_id = ? ORDER BY a.id", (user_id,)):
        by[point].append(int(correct))
    out = {}
    for point, xs in by.items():
        tail = xs[-recent:]
        out[point] = {"n": len(xs), "correct": sum(xs), "recent_n": len(tail), "recent_correct": sum(tail)}
    return out
