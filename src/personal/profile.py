"""Cấp của người học theo kỹ năng (bảng learner_profile): grammar từ bài kiểm tra đầu vào, writing từ CEFR bài viết đầu.
Từ vựng và đọc hiểu để P6 điền."""
import json
import sqlite3

from src import clock


def save_level(con: sqlite3.Connection, user_id: str, skill: str, low: str | None, high: str | None,
               detail: dict | None = None, status: str = "done") -> None:
    con.execute("INSERT INTO learner_profile(user_id, skill, level_low, level_high, detail, status, updated_at) "
                "VALUES (?,?,?,?,?,?,?) ON CONFLICT(user_id, skill) DO UPDATE SET level_low = excluded.level_low, "
                "level_high = excluded.level_high, detail = excluded.detail, status = excluded.status, "
                "updated_at = excluded.updated_at",
                (user_id, skill, low, high, json.dumps(detail or {}, ensure_ascii=False), status, clock.now()))


def get_profile(con: sqlite3.Connection, user_id: str) -> dict[str, dict]:
    out = {}
    for r in con.execute("SELECT * FROM learner_profile WHERE user_id = ?", (user_id,)):
        d = dict(r)
        d["detail"] = json.loads(d["detail"]) if d["detail"] else {}
        out[d["skill"]] = d
    return out


def mark_skipped(con: sqlite3.Connection, user_id: str) -> None:
    """Bỏ qua bài kiểm tra đầu vào (vẫn làm được sau). Không ghi đè kết quả đã làm."""
    if placement_state(con, user_id) != "done":
        save_level(con, user_id, "grammar", None, None, {}, status="skipped")


def placement_state(con: sqlite3.Connection, user_id: str) -> str:
    row = con.execute("SELECT status FROM learner_profile WHERE user_id = ? AND skill = 'grammar'",
                      (user_id,)).fetchone()
    return row[0] if row else "none"


def grammar_band(ladder: float, bands: list) -> tuple[str, str]:
    """Thang độ khó cuối bài kiểm tra → khoảng CEFR (cùng nhãn với cấp viết của P2)."""
    for upper, low, high in bands:
        if ladder < upper:
            return low, high
    return bands[-1][1], bands[-1][2]
