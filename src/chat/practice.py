"""Bài luyện tập từng câu lấy từ ngân hàng đã có, chấm bằng đáp án chuẩn trong SQLite."""
from __future__ import annotations

import sqlite3

from src.bank.grade import grade
from src.bkt.store import load_exercise


def has_single_correct_option(exercise: dict) -> bool:
    """Chỉ nhận câu trắc nghiệm có đúng một lựa chọn được ngân hàng chấm là đúng."""
    if exercise.get("type") not in {"choose", "mcq4"}:
        return True
    options = exercise.get("options") or []
    if len(options) < 2:
        return False
    try:
        return sum(bool(grade(exercise, index)) for index in range(len(options))) == 1
    except (TypeError, ValueError, IndexError):
        return False


def pick_practice_exercise(
    con: sqlite3.Connection, user_id: str, weakest_kcs: list[dict]
) -> dict | None:
    """Chọn bài chưa làm thuộc KC mastery thấp nhất; bỏ qua MCQ mơ hồ hoặc không có đáp án duy nhất."""
    for item in weakest_kcs:
        kc = item.get("kc")
        if not kc:
            continue
        rows = con.execute(
            "SELECT e.id FROM exercise e "
            "WHERE e.kc = ? AND NOT EXISTS ("
            " SELECT 1 FROM attempt a WHERE a.user_id = ? AND a.exercise_id = e.id"
            ") ORDER BY ABS(e.difficulty - ?), e.id",
            (kc, user_id, float(item.get("mastery", 0.5))),
        ).fetchall()
        for row in rows:
            exercise = load_exercise(con, row["id"])
            if has_single_correct_option(exercise):
                return exercise
    return None


def set_active_practice(
    con: sqlite3.Connection, user_id: str, session_id: str, exercise_id: int
) -> None:
    """Lưu câu đang chờ theo phiên hội thoại để tải lại trang vẫn tiếp tục được."""
    owner = con.execute(
        "SELECT 1 FROM chat_session WHERE id = ? AND user_id = ?",
        (session_id, user_id),
    ).fetchone()
    if owner is None:
        raise ValueError("Phiên trò chuyện không tồn tại hoặc không thuộc người dùng này")
    with con:
        con.execute(
            "INSERT INTO chat_practice_state(session_id, user_id, exercise_id) VALUES (?,?,?) "
            "ON CONFLICT(session_id) DO UPDATE SET user_id = excluded.user_id, "
            "exercise_id = excluded.exercise_id, updated_at = datetime('now')",
            (session_id, user_id, exercise_id),
        )


def get_active_practice(
    con: sqlite3.Connection, user_id: str, session_id: str
) -> dict | None:
    row = con.execute(
        "SELECT exercise_id FROM chat_practice_state WHERE session_id = ? AND user_id = ?",
        (session_id, user_id),
    ).fetchone()
    return load_exercise(con, row["exercise_id"]) if row else None


def clear_active_practice(
    con: sqlite3.Connection, user_id: str, session_id: str
) -> None:
    with con:
        con.execute(
            "DELETE FROM chat_practice_state WHERE session_id = ? AND user_id = ?",
            (session_id, user_id),
        )


def answer_text(exercise: dict, answer) -> str:
    """Chuyển lựa chọn của UI thành văn bản dễ hiểu để chatbot giải thích."""
    options = exercise.get("options") or []
    if exercise.get("type") in {"choose", "mcq4"} and isinstance(answer, int):
        return options[answer] if 0 <= answer < len(options) else str(answer)
    if exercise.get("type") == "order" and isinstance(answer, list):
        return " → ".join(
            options[value] if isinstance(value, int) and 0 <= value < len(options) else str(value)
            for value in answer
        )
    return str(answer)


def answer_key_text(exercise: dict) -> str:
    answer = exercise.get("answer")
    if isinstance(answer, list):
        return " / ".join(str(value) for value in answer)
    return str(answer)
