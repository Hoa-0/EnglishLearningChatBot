"""Lịch sử mastery (bảng mastery_history): mỗi lần mastery đổi ghi một dòng, để trang tiến bộ vẽ theo thời gian.

Ghi trong cùng giao dịch với chỗ cập nhật mastery (save_diagnosis, submit_attempt). Dữ liệu trước khi có bảng được dựng
lại bằng backfill_history — chỉ phần suy ra chắc chắn được.
"""
import sqlite3

from src import clock


def record(con: sqlite3.Connection, user_id: str, items: dict[str, float], source: str, ref: str | None,
           at: str | None = None) -> None:
    at = at or clock.now()
    con.executemany("INSERT OR IGNORE INTO mastery_history(user_id, kc, p, source, ref, at) VALUES (?,?,?,?,?,?)",
                    [(user_id, kc, p, source, ref, at) for kc, p in items.items()])


def history(con: sqlite3.Connection, user_id: str) -> list[dict]:
    return [dict(r) for r in con.execute(
        "SELECT kc, p, source, at FROM mastery_history WHERE user_id = ? ORDER BY at, id", (user_id,))]


def backfill_history(con: sqlite3.Connection) -> int:
    """Điền lịch sử cho người dùng chưa có dòng nào: mỗi attempt → mastery_after tại created_at; thêm dòng khởi tạo tại
    bài viết khởi tạo đầu tiên (giá trị = mastery_before của attempt đầu của KC, KC chưa làm thì mastery hiện tại).
    Người có hơn một bài viết khởi tạo thì bỏ dòng khởi tạo (không suy ra chính xác được). Trả số dòng đã thêm."""
    users = [r[0] for r in con.execute(
        "SELECT DISTINCT user_id FROM mastery WHERE user_id NOT IN (SELECT DISTINCT user_id FROM mastery_history)")]
    added = 0
    with con:
        for u in users:
            rows = list(con.execute(
                "SELECT a.id, a.created_at, a.mastery_before, a.mastery_after, a.kind, a.path_id, a.drill_id, e.kc "
                "FROM attempt a JOIN exercise e ON e.id = a.exercise_id WHERE a.user_id = ? ORDER BY a.id", (u,)))
            inits = list(con.execute(
                "SELECT id, created_at FROM essay WHERE user_id = ? AND path_id IS NULL ORDER BY id", (u,)))
            if len(inits) == 1:
                first = {}
                for r in rows:
                    first.setdefault(r["kc"], r["mastery_before"])
                current = {r["kc"]: r["p"] for r in con.execute("SELECT kc, p FROM mastery WHERE user_id = ?", (u,))}
                items = {kc: first.get(kc, p) for kc, p in current.items()}
                record(con, u, items, "essay", f"essay:{inits[0]['id']}", inits[0]["created_at"])
                added += len(items)
            for r in rows:
                if r["mastery_after"] is None:
                    continue
                kind = r["kind"] or ("path" if r["path_id"] else "drill" if r["drill_id"] else "path")
                record(con, u, {r["kc"]: r["mastery_after"]}, kind, f"attempt:{r['id']}", r["created_at"])
                added += 1
    return added
