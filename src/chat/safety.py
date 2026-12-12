"""Bảo vệ chế độ gợi ý: không đưa đáp án vào prompt và chặn câu trả lời có dấu hiệu lộ đáp án."""
import json
import re
import sqlite3


def pending_answer(con: sqlite3.Connection, user_id: str):
    row = con.execute(
        "SELECT e.type, e.answer, e.options FROM path p JOIN exercise e ON e.id = p.pending_exercise_id "
        "WHERE p.user_id = ? AND p.status = 'active' AND p.pending_exercise_id IS NOT NULL "
        "ORDER BY p.rowid DESC LIMIT 1", (user_id,)
    ).fetchone()
    if row is None:
        return None
    answer = json.loads(row["answer"])
    options = json.loads(row["options"]) if row["options"] else None
    if row["type"] in {"choose", "mcq4"} and isinstance(answer, int):
        return options[answer] if options and 0 <= answer < len(options) else None
    return answer


def _normalise(value: str) -> str:
    value = str(value).casefold().replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", re.sub(r"[^\w']+", " ", value, flags=re.UNICODE)).strip()


def answer_leaks(reply: str, expected) -> bool:
    """Phát hiện đáp án nguyên vẹn trong phản hồi; đáp án ngắn được so khớp theo ranh giới từ."""
    if expected is None:
        return False
    candidates = expected if isinstance(expected, (list, tuple)) else [expected]
    output = _normalise(reply)
    for value in candidates:
        if not isinstance(value, (str, int, float)):
            continue
        candidate = _normalise(value)
        if not candidate:
            continue
        # Bỏ qua đáp án một/two ký tự (ví dụ "a", "to") vì dễ trùng từ chức năng trong lời giải thích.
        if len(candidate.replace("'", "")) < 3:
            continue
        if len(candidate.split()) <= 2:
            pattern = r"(?<![\w])" + re.escape(candidate) + r"(?![\w])"
            if re.search(pattern, output):
                return True
        elif candidate in output:
            return True
    return False
