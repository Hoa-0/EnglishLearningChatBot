"""Ghi chẩn đoán (essay + mastery ban đầu) và lượt làm bài (attempt + mastery) vào SQLite (ngày 5)."""
import json
import sqlite3

from src import clock
from src.bank.grade import grade
from src.bkt.evidence import is_mastered
from src.bkt.model import bkt_update
from src.config import load_criteria, load_settings
from src.personal import errors, history, review
from src.scoring.mastery import init_mastery


def get_mastery(con: sqlite3.Connection, user_id: str) -> dict[str, float]:
    return {r["kc"]: r["p"] for r in con.execute("SELECT kc, p FROM mastery WHERE user_id = ?", (user_id,))}


def save_diagnosis(con: sqlite3.Connection, user_id: str, text: str, scores: dict[str, float],
                   prompt: str | None = None, round_: int = 1, init: bool = True,
                   mastery: dict[str, float] | None = None, diag: dict | None = None,
                   path_id: str | None = None) -> tuple[int, dict]:
    """Lưu bài viết và 6 điểm. init=True (bài chẩn đoán): khởi tạo lại mastery mọi KC từ điểm, hoặc dùng
    `mastery` truyền vào (khởi tạo đã điều chỉnh theo chẩn đoán KC, MR1). `diag`: chi tiết chẩn đoán KC, lưu ở
    bảng essay_diag. Bài viết lại (round 2) dùng init=False để giữ mastery đã cập nhật qua lộ trình.
    `path_id`: bài viết kiểm tra cuối chặng thì ghi chặng (lộ trình) vừa xong."""
    crit = load_criteria()
    with con:
        cur = con.execute(
            f"INSERT INTO essay(user_id, round, prompt, text, word_count, path_id, created_at, {', '.join(crit)}) "
            f"VALUES (?,?,?,?,?,?,?,{','.join('?' * len(crit))})",
            (user_id, round_, prompt, text, len(text.split()), path_id, clock.now(), *[scores[c] for c in crit]))
        if diag is not None:
            con.execute("INSERT OR REPLACE INTO essay_diag(essay_id, data) VALUES (?, ?)",
                        (cur.lastrowid, json.dumps(diag, ensure_ascii=False)))
            errors.log_essay(con, user_id, cur.lastrowid, text, diag)
        if init:
            m = mastery if mastery is not None else init_mastery(scores)
            con.executemany(
                "INSERT INTO mastery(user_id, kc, p) VALUES (?,?,?) "
                "ON CONFLICT(user_id, kc) DO UPDATE SET p = excluded.p, updated_at = datetime('now')",
                [(user_id, k, p) for k, p in m.items()])
            history.record(con, user_id, m, "essay", f"essay:{cur.lastrowid}")
        if diag is not None:                                    # bài tập từ lỗi của chính người học
            from src.personal.own_exercises import generate_for_essay
            generate_for_essay(con, user_id, cur.lastrowid, text, diag, get_mastery(con, user_id), load_settings())
    return cur.lastrowid, get_mastery(con, user_id)


def load_diag(con: sqlite3.Connection, essay_id: int) -> dict | None:
    row = con.execute("SELECT data FROM essay_diag WHERE essay_id = ?", (essay_id,)).fetchone()
    return json.loads(row[0]) if row else None


def load_exercise(con: sqlite3.Connection, exercise_id: int) -> dict:
    row = con.execute("SELECT * FROM exercise WHERE id = ?", (exercise_id,)).fetchone()
    if row is None:
        raise ValueError(f"Không có bài tập id {exercise_id}")
    ex = dict(row)
    ex["options"] = json.loads(ex["options"]) if ex["options"] else None
    ex["answer"] = json.loads(ex["answer"])
    return ex


def submit_attempt(con: sqlite3.Connection, user_id: str, exercise_id: int, answer,
                   agent: str | None = None, path_id: str | None = None, step: int | None = None,
                   params: dict | None = None, hinted: bool = False, hint_weight: float | None = None,
                   drill_id: str | None = None, kind: str | None = None) -> dict:
    """Chấm, cập nhật mastery của KC bài tập, ghi attempt và mastery trong CÙNG một giao dịch.
    hinted (MR6): người học đã xin gợi ý trước khi trả lời -> cập nhật giảm trọng số
    p <- p + w·(p_BKT − p), w = hint_weight (mặc định chat.hint_weight trong settings.yaml).
    kind: path | drill | placement | review (mặc định suy từ path_id / drill_id); ghi kèm lịch sử mastery."""
    params = params or load_settings()["bkt"]
    ex = load_exercise(con, exercise_id)
    row = con.execute("SELECT p FROM mastery WHERE user_id = ? AND kc = ?", (user_id, ex["kc"])).fetchone()
    if row is None:
        raise ValueError(f"Người dùng {user_id} chưa được chẩn đoán (chưa có mastery {ex['kc']})")
    before = row["p"]
    correct = grade(ex, answer)
    after = bkt_update(before, correct, ex["type"], params)
    if hinted:
        w = load_settings()["chat"]["hint_weight"] if hint_weight is None else hint_weight
        if not 0 <= w <= 1:
            raise ValueError(f"hint_weight phải trong [0, 1]: {w}")
        after = before + w * (after - before)
    kind = kind or ("path" if path_id else "drill" if drill_id else None)
    at = clock.now()
    cfg = load_settings()
    n_before = con.execute(
        "SELECT COUNT(*) FROM attempt a JOIN exercise e ON e.id = a.exercise_id "
        "WHERE a.user_id = ? AND e.kc = ? AND a.correct = 1 AND a.hinted = 0", (user_id, ex["kc"])).fetchone()[0]
    n_after = n_before + int(correct and not hinted)
    with con:
        cur = con.execute(
            "INSERT INTO attempt(user_id, exercise_id, path_id, step, agent, answer, correct, "
            "mastery_before, mastery_after, hinted, drill_id, kind, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (user_id, exercise_id, path_id, step, agent, json.dumps(answer, ensure_ascii=False),
             int(correct), before, after, int(hinted), drill_id, kind, at))
        con.execute("UPDATE mastery SET p = ?, updated_at = datetime('now') WHERE user_id = ? AND kc = ?",
                    (after, user_id, ex["kc"]))
        if kind:
            history.record(con, user_id, {ex["kc"]: after}, kind, f"attempt:{cur.lastrowid}", at)
        if not correct:
            errors.log_attempt(con, user_id, cur.lastrowid, ex, answer, at)
        review.maybe_enter(con, user_id, ex["kc"], is_mastered(before, n_before, cfg), is_mastered(after, n_after, cfg),
                           cfg["personal"]["review"]["intervals_days"])
    return {"exercise_id": exercise_id, "kc": ex["kc"], "correct": correct, "before": before, "after": after,
            "hinted": hinted, "attempt_id": cur.lastrowid, "correct_before": n_before, "correct_after": n_after}
