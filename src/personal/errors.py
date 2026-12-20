"""Sổ lỗi (bảng error_log): gộp lỗi từ bài viết, bài làm sai và hội thoại thực hành (P3 phần B gọi log_error).

Chỉnh sửa bài viết mà người học bấm "bỏ qua" vẫn nằm trong bảng nhưng bị ẩn khi đọc (bấm lại "chấp nhận" là hiện lại).
"""
import json
import sqlite3
from datetime import timedelta

from src import clock
from src.bank.focus import fill, has_focus
from src.personal.sentences import apply_in_sentence, sentence_edits


def log_error(con: sqlite3.Connection, user_id: str, kc: str, error_type: str | None, original: str, correction: str,
              source: str, ref: str, at: str | None = None) -> None:
    """Ghi một lỗi (bỏ qua nếu đã có cùng nguồn + ref). Người gọi lo giao dịch."""
    con.execute("INSERT OR IGNORE INTO error_log(user_id, kc, error_type, original, correction, source, ref, created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (user_id, kc, error_type, original, correction, source, ref, at or clock.now()))


def _known_kcs(con) -> set[str]:
    return {r[0] for r in con.execute("SELECT code FROM kc")}


def log_essay(con: sqlite3.Connection, user_id: str, essay_id: int, text: str, diag: dict | None,
              at: str | None = None) -> int:
    """Mỗi chỉnh sửa có KC → một dòng: câu chứa lỗi và câu đó chỉ sửa đúng chỉnh sửa này."""
    if not diag:
        return 0
    edits, kcs, n = diag.get("edits") or [], _known_kcs(con), 0
    for i, e in enumerate(edits):
        # Chẩn đoán cũ chưa có vị trí ký tự: trang bài viết dựng lại và ĐÁNH SỐ LẠI chỉnh sửa (ensure_spans), nên ghi
        # theo chỉ số cũ sẽ lệch với edit_decision. Bỏ qua; ensure_spans ghi lại sau khi dựng.
        if e.get("kc") not in kcs or "char_start" not in e:
            continue
        found = sentence_edits(text, edits, i)
        if found:
            raw, local, li = found
            original, correction = " ".join(raw.split()), apply_in_sentence(raw, local, {li})
        else:
            original, correction = e.get("orig") or "", e.get("correction") or ""
        log_error(con, user_id, e["kc"], e.get("type"), original, correction, "essay", f"{essay_id}:{i}", at)
        n += 1
    return n


def _as_text(v) -> str:
    if isinstance(v, list):
        return " ".join(str(x) for x in v)
    return "" if v is None else str(v)


def log_attempt(con: sqlite3.Connection, user_id: str, attempt_id: int, ex: dict, answer, at: str | None = None) -> None:
    """Bài làm sai: câu trả lời của người học (bài chọn: chữ của phương án đã chọn) và đáp án đúng."""
    options = ex.get("options") or []
    if isinstance(answer, int) and not isinstance(answer, bool):
        answer = options[answer] if 0 <= answer < len(options) else answer
    elif isinstance(answer, list):
        answer = [options[a] if isinstance(a, int) and not isinstance(a, bool) and 0 <= a < len(options) else a
                  for a in answer]
    correct = ex["answer"][0] if isinstance(ex["answer"], list) and ex["type"] != "order" else ex["answer"]
    if has_focus(ex):                                 # bài phần in đậm: ghi cả câu cho dễ đọc trong sổ lỗi
        answer, correct = fill(ex["prompt"], _as_text(answer)), fill(ex["prompt"], _as_text(correct))
    log_error(con, user_id, ex["kc"], ex["type"], _as_text(answer), _as_text(correct), "exercise", str(attempt_id), at)


_HIDE_IGNORED = (" AND NOT (l.source = 'essay' AND EXISTS (SELECT 1 FROM edit_decision d WHERE d.decision = 'ignore' "
                 "AND d.essay_id || ':' || d.edit_index = l.ref))")


def list_errors(con: sqlite3.Connection, user_id: str, kc: str | None = None, source: str | None = None,
                limit: int = 200) -> list[dict]:
    sql, args = "SELECT l.* FROM error_log l WHERE l.user_id = ?" + _HIDE_IGNORED, [user_id]
    if kc:
        sql += " AND l.kc = ?"
        args.append(kc)
    if source:
        sql += " AND l.source = ?"
        args.append(source)
    sql += " ORDER BY l.created_at DESC, l.id DESC LIMIT ?"
    out = []
    for r in con.execute(sql, [*args, limit]):
        d = dict(r)
        head = d["ref"].split(":")[0]
        d["link"] = {"essay": f"/essays/{head}", "conversation": f"/talk/{head}"}.get(d["source"])
        out.append(d)
    return out


def error_counts(con: sqlite3.Connection, user_id: str, days: int = 7) -> dict[str, int]:
    since = (clock.today() - timedelta(days=days - 1)).isoformat()
    return {r[0]: r[1] for r in con.execute(
        "SELECT l.kc, COUNT(*) FROM error_log l WHERE l.user_id = ? AND l.created_at >= ?" + _HIDE_IGNORED +
        " GROUP BY l.kc", (user_id, since))}


def backfill_errors(con: sqlite3.Connection) -> int:
    """Điền sổ lỗi từ essay_diag và attempt sai có từ trước (idempotent). Trả số dòng mới."""
    before = con.execute("SELECT COUNT(*) FROM error_log").fetchone()[0]
    with con:
        for r in con.execute("SELECT e.id, e.user_id, e.text, e.created_at, d.data FROM essay e "
                             "JOIN essay_diag d ON d.essay_id = e.id").fetchall():
            log_essay(con, r["user_id"], r["id"], r["text"], json.loads(r["data"]), r["created_at"])
        for r in con.execute("SELECT a.id, a.user_id, a.answer, a.created_at, x.kc, x.type, x.options, x.answer AS key "
                             "FROM attempt a JOIN exercise x ON x.id = a.exercise_id WHERE a.correct = 0").fetchall():
            ex = {"kc": r["kc"], "type": r["type"], "answer": json.loads(r["key"]),
                  "options": json.loads(r["options"]) if r["options"] else None}
            log_attempt(con, r["user_id"], r["id"], ex, json.loads(r["answer"]) if r["answer"] else "", r["created_at"])
    return con.execute("SELECT COUNT(*) FROM error_log").fetchone()[0] - before
