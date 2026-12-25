"""Lịch ôn ngắt quãng theo hộp Leitner, mỗi KC một hộp (bảng review_box).

KC vào lịch (hộp 1) khi một lượt làm bài làm KC thành vững (mastery ≥ θ VÀ đủ mastery.min_correct câu đúng không
gợi ý — src/bkt/evidence.py); mastery khởi tạo từ bài viết không tính.
Ôn đúng hết các câu của KC → lên một hộp, sai câu nào → về hộp 1; hạn ôn = hôm nay + khoảng cách của hộp.
"""
import sqlite3
from datetime import date, timedelta

from src import clock


def _due(box: int, intervals: list[int]) -> str:
    return (clock.today() + timedelta(days=intervals[box - 1])).isoformat()


def maybe_enter(con: sqlite3.Connection, user_id: str, kc: str, was_mastered: bool, now_mastered: bool,
                intervals: list[int]) -> bool:
    if was_mastered or not now_mastered:
        return False
    cur = con.execute("INSERT OR IGNORE INTO review_box(user_id, kc, box, due_on, updated_at) VALUES (?,?,1,?,?)",
                      (user_id, kc, _due(1, intervals), clock.now()))
    return cur.rowcount > 0


def due_kcs(con: sqlite3.Connection, user_id: str, max_kcs: int) -> list[str]:
    return [r[0] for r in con.execute(
        "SELECT kc FROM review_box WHERE user_id = ? AND due_on <= ? ORDER BY due_on, kc LIMIT ?",
        (user_id, clock.today().isoformat(), max_kcs))]


def apply_result(con: sqlite3.Connection, user_id: str, kc: str, all_correct: bool, intervals: list[int]) -> dict:
    row = con.execute("SELECT box FROM review_box WHERE user_id = ? AND kc = ?", (user_id, kc)).fetchone()
    box = min((row[0] if row else 0) + 1, len(intervals)) if all_correct else 1
    due = _due(box, intervals)
    con.execute("INSERT INTO review_box(user_id, kc, box, due_on, updated_at) VALUES (?,?,?,?,?) "
                "ON CONFLICT(user_id, kc) DO UPDATE SET box = excluded.box, due_on = excluded.due_on, "
                "updated_at = excluded.updated_at", (user_id, kc, box, due, clock.now()))
    return {"kc": kc, "box": box, "due_on": due}


def postpone(con: sqlite3.Connection, user_id: str, kc: str, intervals: list[int]) -> None:
    """KC đến hạn nhưng không còn bài để ôn: giữ hộp, dời hạn theo khoảng cách của hộp (không kẹt "đến hạn" mãi)."""
    row = con.execute("SELECT box FROM review_box WHERE user_id = ? AND kc = ?", (user_id, kc)).fetchone()
    if row:
        con.execute("UPDATE review_box SET due_on = ?, updated_at = ? WHERE user_id = ? AND kc = ?",
                    (_due(row[0], intervals), clock.now(), user_id, kc))


def next_review_on(con: sqlite3.Connection, user_id: str) -> date | None:
    row = con.execute("SELECT MIN(due_on) FROM review_box WHERE user_id = ?", (user_id,)).fetchone()
    return date.fromisoformat(row[0]) if row and row[0] else None


def backfill_review(con: sqlite3.Connection, theta: float, min_correct: int, intervals: list[int]) -> int:
    """KC đang vững nhờ làm bài (mastery ≥ θ VÀ ≥ min_correct câu đúng không gợi ý) mà chưa có trong lịch → hộp 1,
    đến hạn sau intervals[0] ngày."""
    rows = con.execute(
        "SELECT m.user_id, m.kc FROM mastery m "
        "JOIN (SELECT a.user_id, e.kc, SUM(a.correct = 1 AND a.hinted = 0) AS n FROM attempt a "
        "      JOIN exercise e ON e.id = a.exercise_id GROUP BY a.user_id, e.kc) c "
        "  ON c.user_id = m.user_id AND c.kc = m.kc "
        "WHERE m.p >= ? AND c.n >= ? "
        "AND NOT EXISTS (SELECT 1 FROM review_box r WHERE r.user_id = m.user_id AND r.kc = m.kc) "
        "ORDER BY m.user_id, m.kc", (theta, min_correct)).fetchall()
    with con:
        for u, kc in rows:
            con.execute("INSERT OR IGNORE INTO review_box(user_id, kc, box, due_on, updated_at) VALUES (?,?,1,?,?)",
                        (u, kc, _due(1, intervals), clock.now()))
    return len(rows)
