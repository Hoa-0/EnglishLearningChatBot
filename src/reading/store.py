"""Nạp câu hỏi đọc hiểu (JSONL do generate_reading_questions.py ghi) vào DB và đọc ra cho người học.

Chỉ câu đã qua kiểm tra (`passed`), chỉ bài còn trong kho tri thức. Phương án đã được trộn lúc sinh (trước khi kiểm),
nên nạp giữ nguyên thứ tự trong file.
"""
import json
import sqlite3
from pathlib import Path

from src.config import ROOT, load_settings
from src.reading.generate import read_rows as read_jsonl  # noqa: F401 — dùng chung cách đọc (bỏ dòng hỏng)
from src.reading.text import trim_passage


def _path(p) -> Path:
    p = Path(p)
    return p if p.is_absolute() else ROOT / p


def load_questions(con: sqlite3.Connection, path=None) -> dict:
    cfg = load_settings()["reading"]
    rows = read_jsonl(_path(path or cfg["questions_file"]))
    known = {r[0]: (r[1], json.loads(r[2]).get("text", "")) for r in con.execute(
        "SELECT id, cefr, body FROM kb_item WHERE kind = 'reading'")}
    texts, qrows, by_level = [], [], {}
    for rid, row in rows.items():
        if row.get("status") != "ok" or rid not in known:
            continue
        ok = [(i, q) for i, q in enumerate(row.get("questions") or []) if q.get("passed")]
        if not ok:
            continue
        cefr, full = known[rid]
        texts.append((rid, trim_passage(full, int(cfg["max_words"]))))
        for i, q in ok:
            qrows.append((rid, i, q["kind"], q["question"], json.dumps(q["options"], ensure_ascii=False),
                          int(q["answer"]), q.get("evidence")))
        by_level[cefr] = by_level.get(cefr, 0) + 1
    with con:
        con.execute("DELETE FROM reading_question")
        con.execute("DELETE FROM reading_text")
        con.executemany("INSERT INTO reading_text(reading_id, text) VALUES (?,?)", texts)
        con.executemany("INSERT INTO reading_question(reading_id, position, kind, question, options, answer, evidence) "
                        "VALUES (?,?,?,?,?,?,?)", qrows)
    return {"passages": len(texts), "questions": len(qrows), "by_level": by_level}


def passages(con: sqlite3.Connection, level: str, min_questions: int) -> list[dict]:
    return [{"id": r[0], "title": r[1], "cefr": r[2], "words": len(r[3].split()), "n_questions": r[4]}
            for r in con.execute(
                "SELECT k.id, k.title, k.cefr, t.text, COUNT(q.id) FROM kb_item k JOIN reading_text t ON t.reading_id = k.id "
                "JOIN reading_question q ON q.reading_id = k.id WHERE k.kind = 'reading' AND k.cefr = ? "
                "GROUP BY k.id HAVING COUNT(q.id) >= ? ORDER BY k.id", (level, min_questions))]


def passage(con: sqlite3.Connection, reading_id: str) -> dict | None:
    r = con.execute("SELECT k.id, k.title, k.cefr, t.text, k.source, k.license FROM kb_item k "
                    "JOIN reading_text t ON t.reading_id = k.id WHERE k.id = ?", (reading_id,)).fetchone()
    if r is None:
        return None
    qs = [{"id": q[0], "position": q[1], "kind": q[2], "question": q[3], "options": json.loads(q[4]), "answer": q[5],
           "evidence": q[6]} for q in con.execute(
        "SELECT id, position, kind, question, options, answer, evidence FROM reading_question WHERE reading_id = ? "
        "ORDER BY position", (reading_id,))]
    return {"id": r[0], "title": r[1], "cefr": r[2], "text": r[3], "source": r[4], "license": r[5], "questions": qs}
