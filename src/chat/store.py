"""Lịch sử chat (MR6) trong bảng `chat`. Chỉ ghi/đọc bảng chat — không chạm mastery, attempt, path."""
import json
import sqlite3
import uuid


def add_message(con: sqlite3.Connection, user_id: str, page: str, role: str, kind: str, text: str,
                source: str | None = None, path_id: str | None = None, step: int | None = None,
                exercise_id: int | None = None, essay_id: int | None = None, edit_index: int | None = None,
                session_id: str | None = None, meta: dict | None = None) -> int:
    with con:
        cur = con.execute(
            "INSERT INTO chat(user_id, page, path_id, step, exercise_id, essay_id, role, kind, source, text, "
            "edit_index, session_id, meta) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (user_id, page, path_id, step, exercise_id, essay_id, role, kind, source, text, edit_index, session_id,
             json.dumps(meta, ensure_ascii=False) if meta else None))
    return cur.lastrowid


def _msg(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["meta"] = json.loads(d["meta"]) if d.get("meta") else None
    return d


def thread(con: sqlite3.Connection, user_id: str, page: str, path_id: str | None = None, step: int | None = None,
           essay_id: int | None = None, session_id: str | None = None) -> list[dict]:
    """Tin nhắn của một mạch hội thoại: trang lộ trình theo (lộ trình, bước); trang bài viết theo bài viết; trang
    /tutor theo phiên. Lời giải thích từng lỗi của bài viết (edit_index) hiện trong thẻ lỗi, không thuộc mạch."""
    q, args = "SELECT * FROM chat WHERE user_id = ? AND page = ? AND edit_index IS NULL", [user_id, page]
    for col, v in (("path_id", path_id), ("step", step), ("essay_id", essay_id), ("session_id", session_id)):
        if v is not None:
            q += f" AND {col} = ?"
            args.append(v)
    return [_msg(r) for r in con.execute(q + " ORDER BY id", args)]


def thread_key(page: str, *, path_id: str | None = None, step: int | None = None, essay_id: int | None = None,
               session_id: str | None = None) -> str:
    """Khóa chuỗi của một mạch (dùng cho chat_memory)."""
    if page == "path":
        return f"path:{path_id}:{step}"
    if page == "tutor":
        return f"tutor:{session_id}"
    return f"essay:{essay_id}"


# --- phiên trò chuyện chung (/tutor) ------------------------------------------------------
def create_session(con: sqlite3.Connection, user_id: str) -> str:
    sid = uuid.uuid4().hex
    with con:
        con.execute("INSERT INTO chat_session(id, user_id) VALUES (?, ?)", (sid, user_id))
    return sid


def list_sessions(con: sqlite3.Connection, user_id: str) -> list[dict]:
    return [dict(r) for r in con.execute(
        "SELECT id, title, created_at, updated_at FROM chat_session WHERE user_id = ? "
        "ORDER BY updated_at DESC, rowid DESC", (user_id,))]


def get_session(con: sqlite3.Connection, user_id: str, session_id: str) -> dict | None:
    row = con.execute("SELECT id, title, created_at, updated_at FROM chat_session WHERE id = ? AND user_id = ?",
                      (session_id, user_id)).fetchone()
    return dict(row) if row else None


def touch_session(con: sqlite3.Connection, session_id: str, first_question: str | None, title_chars: int) -> None:
    """Cập nhật updated_at; phiên chưa có tiêu đề thì lấy dòng đầu của câu hỏi, cắt title_chars ký tự."""
    title = (first_question or "").strip().splitlines()[0][:title_chars] if (first_question or "").strip() else None
    with con:
        con.execute("UPDATE chat_session SET updated_at = strftime('%Y-%m-%d %H:%M:%f', 'now'), "
                    "title = COALESCE(title, ?) WHERE id = ?", (title, session_id))


# --- trí nhớ của mạch ---------------------------------------------------------------------
def get_memory(con: sqlite3.Connection, thread: str) -> dict:
    row = con.execute("SELECT summary, summary_upto, focus FROM chat_memory WHERE thread = ?", (thread,)).fetchone()
    if row is None:
        return {"summary": None, "summary_upto": None, "focus": None}
    return {"summary": row["summary"], "summary_upto": row["summary_upto"],
            "focus": json.loads(row["focus"]) if row["focus"] else None}


def save_memory(con: sqlite3.Connection, user_id: str, thread: str, **fields) -> None:
    """Ghi một số trường (summary, summary_upto, focus); trường không truyền giữ nguyên."""
    cur = get_memory(con, thread)
    cur.update({k: v for k, v in fields.items() if k in cur})
    with con:
        con.execute("INSERT INTO chat_memory(thread, user_id, summary, summary_upto, focus) VALUES (?,?,?,?,?) "
                    "ON CONFLICT(thread) DO UPDATE SET summary = excluded.summary, "
                    "summary_upto = excluded.summary_upto, focus = excluded.focus, updated_at = datetime('now')",
                    (thread, user_id, cur["summary"], cur["summary_upto"],
                     json.dumps(cur["focus"], ensure_ascii=False) if cur["focus"] is not None else None))


def has_kind(con: sqlite3.Connection, user_id: str, kind: str, path_id: str, step: int) -> bool:
    return con.execute("SELECT 1 FROM chat WHERE user_id = ? AND kind = ? AND path_id = ? AND step = ? LIMIT 1",
                       (user_id, kind, path_id, step)).fetchone() is not None


def edit_explanation(con: sqlite3.Connection, user_id: str, essay_id: int, edit_index: int) -> dict | None:
    row = con.execute("SELECT text, source FROM chat WHERE user_id = ? AND essay_id = ? AND edit_index = ? "
                      "AND kind = 'explain' ORDER BY id LIMIT 1", (user_id, essay_id, edit_index)).fetchone()
    return {"text": row["text"], "source": row["source"]} if row else None
