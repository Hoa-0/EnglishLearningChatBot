"""Lịch sử chat (MR6) trong bảng `chat`. Chỉ ghi/đọc bảng chat — không chạm mastery, attempt, path."""
import sqlite3


def add_message(con: sqlite3.Connection, user_id: str, page: str, role: str, kind: str, text: str,
                source: str | None = None, path_id: str | None = None, step: int | None = None,
                exercise_id: int | None = None, essay_id: int | None = None, edit_index: int | None = None) -> int:
    with con:
        cur = con.execute(
            "INSERT INTO chat(user_id, page, path_id, step, exercise_id, essay_id, role, kind, source, text, "
            "edit_index) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (user_id, page, path_id, step, exercise_id, essay_id, role, kind, source, text, edit_index))
    return cur.lastrowid


def thread(con: sqlite3.Connection, user_id: str, page: str, path_id: str | None = None, step: int | None = None,
           essay_id: int | None = None) -> list[dict]:
    """Tin nhắn của một mạch hội thoại: trang lộ trình theo (lộ trình, bước); trang bài viết theo bài viết. Lời giải
    thích từng lỗi của bài viết (edit_index) hiện trong thẻ lỗi, không thuộc mạch hội thoại."""
    q, args = "SELECT * FROM chat WHERE user_id = ? AND page = ? AND edit_index IS NULL", [user_id, page]
    for col, v in (("path_id", path_id), ("step", step), ("essay_id", essay_id)):
        if v is not None:
            q += f" AND {col} = ?"
            args.append(v)
    return [dict(r) for r in con.execute(q + " ORDER BY id", args)]


def has_kind(con: sqlite3.Connection, user_id: str, kind: str, path_id: str, step: int) -> bool:
    return con.execute("SELECT 1 FROM chat WHERE user_id = ? AND kind = ? AND path_id = ? AND step = ? LIMIT 1",
                       (user_id, kind, path_id, step)).fetchone() is not None


def edit_explanation(con: sqlite3.Connection, user_id: str, essay_id: int, edit_index: int) -> dict | None:
    row = con.execute("SELECT text, source FROM chat WHERE user_id = ? AND essay_id = ? AND edit_index = ? "
                      "AND kind = 'explain' ORDER BY id LIMIT 1", (user_id, essay_id, edit_index)).fetchone()
    return {"text": row["text"], "source": row["source"]} if row else None
