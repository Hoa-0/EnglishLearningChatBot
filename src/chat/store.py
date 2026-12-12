"""Lưu phiên hội thoại và tin nhắn gia sư trong SQLite."""
import sqlite3
import uuid


def create_chat_session(con: sqlite3.Connection, user_id: str, title: str = "Cuộc trò chuyện mới") -> str:
    session_id = uuid.uuid4().hex
    with con:
        con.execute(
            "INSERT INTO chat_session(id, user_id, title) VALUES (?, ?, ?)",
            (session_id, user_id, title[:72]),
        )
    return session_id


def list_chat_sessions(con: sqlite3.Connection, user_id: str, limit: int = 20) -> list[dict]:
    rows = con.execute(
        "SELECT id, title, created_at, updated_at FROM chat_session "
        "WHERE user_id = ? ORDER BY updated_at DESC, rowid DESC LIMIT ?",
        (user_id, limit),
    ).fetchall()
    return [dict(row) for row in rows]


def get_chat_messages(con: sqlite3.Connection, user_id: str, session_id: str) -> list[dict]:
    owner = con.execute(
        "SELECT 1 FROM chat_session WHERE id = ? AND user_id = ?", (session_id, user_id)
    ).fetchone()
    if owner is None:
        raise ValueError("Phiên trò chuyện không tồn tại hoặc không thuộc người dùng này")
    rows = con.execute(
        "SELECT id, role, content, intent, source, created_at FROM chat_message "
        "WHERE session_id = ? ORDER BY id",
        (session_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def save_chat_message(
    con: sqlite3.Connection,
    user_id: str,
    session_id: str,
    role: str,
    content: str,
    intent: str | None = None,
    source: str | None = None,
    context_json: str | None = None,
) -> int:
    if role not in {"user", "assistant"}:
        raise ValueError("Vai trò tin nhắn chỉ được là user hoặc assistant")
    if not content or not content.strip():
        raise ValueError("Nội dung tin nhắn không được để trống")
    owner = con.execute(
        "SELECT 1 FROM chat_session WHERE id = ? AND user_id = ?", (session_id, user_id)
    ).fetchone()
    if owner is None:
        raise ValueError("Phiên trò chuyện không tồn tại hoặc không thuộc người dùng này")
    with con:
        cur = con.execute(
            "INSERT INTO chat_message(session_id, role, content, intent, source, context_json) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, role, content.strip(), intent, source, context_json),
        )
        if role == "user":
            title = content.strip().replace("\\n", " ")[:72]
            con.execute(
                "UPDATE chat_session SET title = CASE WHEN title = 'Cuộc trò chuyện mới' "
                "THEN ? ELSE title END, updated_at = datetime('now') WHERE id = ?",
                (title, session_id),
            )
        else:
            con.execute(
                "UPDATE chat_session SET updated_at = datetime('now') WHERE id = ?", (session_id,)
            )
    return int(cur.lastrowid)
