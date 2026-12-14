"""Nhóm từ NGSL theo cấp: trong mỗi cấp sắp theo thứ hạng, cắt mỗi `size` từ.

Nhóm tính lại từ bảng `vocab` mỗi lần (vài nghìn dòng, rẻ), không lưu bảng nhóm. Nhóm cuối của một cấp ít hơn
size // 2 từ thì gộp vào nhóm trước. Mã nhóm "<cấp>-<số thứ tự 2 chữ số>" (A2-03).
"""
import sqlite3

from src.personal.profile import get_profile

_ORDER = ["A1", "A2", "B1", "B2", "C1", "C2"]


def build_groups(con: sqlite3.Connection, size: int, levels: list[str]) -> list[dict]:
    rows = con.execute("SELECT word, cefr FROM vocab WHERE cefr IS NOT NULL "
                       "ORDER BY rank IS NULL, rank, word").fetchall()
    out = []
    for level in levels:
        words = [r[0] for r in rows if r[1] == level]
        chunks = [words[i:i + size] for i in range(0, len(words), size)]
        if len(chunks) > 1 and len(chunks[-1]) < size // 2:
            chunks[-2].extend(chunks.pop())
        out += [{"id": f"{level}-{i:02d}", "level": level, "index": i, "label": f"{level} · nhóm {i}", "words": c}
                for i, c in enumerate(chunks, start=1)]
    return out


def get_group(con: sqlite3.Connection, group_id: str, size: int, levels: list[str]) -> dict | None:
    level = group_id.split("-")[0]
    if level not in levels:
        return None
    return next((g for g in build_groups(con, size, [level]) if g["id"] == group_id), None)


def default_level(con: sqlite3.Connection, user_id: str, cfg: dict) -> str:
    """Cấp viết (cận dưới) kẹp vào các cấp có nhóm; chưa có cấp viết → default_level."""
    levels = cfg["levels"]
    low = (get_profile(con, user_id).get("writing") or {}).get("level_low")
    if low not in _ORDER:
        return cfg["default_level"]
    if low in levels:
        return low
    below = [lv for lv in levels if _ORDER.index(lv) <= _ORDER.index(low)]
    return below[-1] if below else levels[0]
