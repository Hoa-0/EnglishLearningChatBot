"""Thẻ ghi nhớ theo từ, lịch Leitner (bảng vocab_card); khoảng cách = personal.review.intervals_days.

Từ mới vào hộp 1 bất kể người học tự đánh giá thế nào; ôn: nhớ → lên một hộp, quên → hộp 1;
hạn = hôm nay + khoảng cách của hộp. Tự đánh giá không cập nhật BKT.
"""
import sqlite3
from datetime import timedelta

from src import clock


def _due(box: int, intervals: list[int]) -> str:
    return (clock.today() + timedelta(days=intervals[box - 1])).isoformat()


def _get(con, user_id, word) -> dict | None:
    r = con.execute("SELECT word, box, due_on FROM vocab_card WHERE user_id = ? AND word = ?",
                    (user_id, word)).fetchone()
    return {"word": r[0], "box": r[1], "due_on": r[2]} if r else None


def _put(con, user_id, word, box, intervals) -> dict:
    due, now = _due(box, intervals), clock.now()
    con.execute("INSERT INTO vocab_card(user_id, word, box, due_on, created_at, updated_at) VALUES (?,?,?,?,?,?) "
                "ON CONFLICT(user_id, word) DO UPDATE SET box = excluded.box, due_on = excluded.due_on, "
                "updated_at = excluded.updated_at", (user_id, word, box, due, now, now))
    return {"word": word, "box": box, "due_on": due}


def introduce(con: sqlite3.Connection, user_id: str, word: str, intervals: list[int]) -> dict:
    with con:
        return _get(con, user_id, word) or _put(con, user_id, word, 1, intervals)


def rate(con: sqlite3.Connection, user_id: str, word: str, remembered: bool, intervals: list[int]) -> dict:
    with con:
        card = _get(con, user_id, word)
        if card is None:
            return _put(con, user_id, word, 1, intervals)
        box = min(card["box"] + 1, len(intervals)) if remembered else 1
        return _put(con, user_id, word, box, intervals)


def reset(con: sqlite3.Connection, user_id: str, word: str, intervals: list[int]) -> dict:
    """Làm sai từ này trong lượt học: về hộp 1 (tạo thẻ nếu chưa có). Gọi bên trong giao dịch của người gọi."""
    return _put(con, user_id, word, 1, intervals)


def due_words(con: sqlite3.Connection, user_id: str, limit: int) -> list[str]:
    return [r[0] for r in con.execute("SELECT word FROM vocab_card WHERE user_id = ? AND due_on <= ? "
                                      "ORDER BY due_on, word LIMIT ?", (user_id, clock.today().isoformat(), limit))]


def count_due(con: sqlite3.Connection, user_id: str) -> int:
    return con.execute("SELECT COUNT(*) FROM vocab_card WHERE user_id = ? AND due_on <= ?",
                       (user_id, clock.today().isoformat())).fetchone()[0]


def new_words(con: sqlite3.Connection, user_id: str, words: list[str]) -> list[str]:
    have = {r[0] for r in con.execute("SELECT word FROM vocab_card WHERE user_id = ?", (user_id,))}
    return [w for w in words if w not in have]


def card_boxes(con: sqlite3.Connection, user_id: str, words: list[str]) -> dict[str, int]:
    have = dict(con.execute("SELECT word, box FROM vocab_card WHERE user_id = ?", (user_id,)).fetchall())
    return {w: have[w] for w in words if w in have}


def box_counts(con: sqlite3.Connection, user_id: str) -> dict[int, int]:
    return dict(con.execute("SELECT box, COUNT(*) FROM vocab_card WHERE user_id = ? GROUP BY box ORDER BY box",
                            (user_id,)).fetchall())
