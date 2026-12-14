"""Kiểm tra kho bài tập và nạp vào bảng `exercise` (ngày 4)."""
import json
import sqlite3
from collections import Counter, defaultdict


def source_name(source: dict) -> str:
    """Tên nguồn ngắn cho bảng đếm: kho lỗi (wi, fce) hoặc giáo trình (bissonnette, ...)."""
    return source.get("corpus") or source.get("book") or "?"


def _has_answer(ans) -> bool:
    return bool(ans) and not (isinstance(ans, str) and not ans.strip())


def check_bank(items: list[dict], kcs: list[str], min_per_kc: int, min_levels: int) -> list[str]:
    """Danh sách vấn đề; rỗng nghĩa là kho đạt tiêu chí ngày 4."""
    probs = []
    for i, e in enumerate(items):
        missing = [k for k, ok in (("đáp án", _has_answer(e.get("answer"))),
                                   ("độ khó", e.get("difficulty") is not None),
                                   ("nguồn", bool(e.get("source")))) if not ok]
        if missing:
            probs.append(f"bài #{i} ({e.get('kc')}) thiếu {', '.join(missing)}")
    per_kc = Counter(e["kc"] for e in items)
    levels = defaultdict(set)
    for e in items:
        if e.get("difficulty") is not None:
            levels[e["kc"]].add(round(float(e["difficulty"]), 3))
    for k in kcs:
        if per_kc[k] < min_per_kc:
            probs.append(f"{k}: chỉ có {per_kc[k]} bài (cần >= {min_per_kc})")
        if len(levels[k]) < min_levels:
            probs.append(f"{k}: chỉ có {len(levels[k])} mức độ khó (cần >= {min_levels})")
    return probs


def load_exercises(con: sqlite3.Connection, items: list[dict]) -> int:
    """Xóa và nạp lại toàn bộ bảng exercise. Từ chối nếu đã có attempt (id bài sẽ đổi)."""
    if con.execute("SELECT COUNT(*) FROM attempt").fetchone()[0]:
        raise RuntimeError("Bảng attempt đã có dữ liệu: nạp lại kho sẽ làm hỏng liên kết attempt -> exercise")
    if con.execute("SELECT COUNT(*) FROM path").fetchone()[0]:
        raise RuntimeError("Bảng path đã có dữ liệu: nạp lại kho sẽ làm hỏng bài đang chờ của lộ trình")
    cols = {r[1] for r in con.execute("PRAGMA table_info(exercise)")}
    if "owner_user_id" in cols and con.execute(
            "SELECT 1 FROM exercise WHERE owner_user_id IS NOT NULL LIMIT 1").fetchone():
        raise RuntimeError("Đã có bài tập cá nhân (sinh từ lỗi trong bài viết): nạp lại kho sẽ làm hỏng id của chúng")
    rows = [(e["kc"], e["type"], e["prompt"],
             None if e.get("options") is None else json.dumps(e["options"], ensure_ascii=False),
             json.dumps(e["answer"], ensure_ascii=False), float(e["difficulty"]), e.get("cefr"),
             json.dumps(e["source"], ensure_ascii=False)) for e in items]
    with con:
        if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'exercise_point'").fetchone():
            con.execute("DELETE FROM exercise_point")          # nhãn điểm ngữ pháp trỏ vào id cũ; phân loại lại sau
        con.execute("DELETE FROM exercise")
        con.execute("DELETE FROM sqlite_sequence WHERE name = 'exercise'")
        con.executemany("INSERT INTO exercise(kc, type, prompt, options, answer, difficulty, cefr, source) "
                        "VALUES (?,?,?,?,?,?,?,?)", rows)
    return len(rows)


def count_rows(items: list[dict]) -> list[tuple[str, str, float, int]]:
    """(KC, nguồn, độ khó, số bài), sắp theo KC rồi nguồn rồi độ khó."""
    c = Counter((e["kc"], source_name(e["source"]), float(e["difficulty"])) for e in items)
    order = lambda k: (int(k[0][0][1:]), k[0][1], k[0][2])  # noqa: E731 — K2 < K10
    return [(kc, src, d, n) for (kc, src, d), n in sorted(c.items(), key=order)]
