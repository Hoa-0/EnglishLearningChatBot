"""Nộp một bài đọc: mỗi câu cập nhật mức nắm vững (BKT, dạng mcq4) của kỹ năng đọc tương ứng; một giao dịch."""
import sqlite3

from src import clock
from src.bkt.model import bkt_update
from src.reading.store import passage
from src.vocab.groups import default_level as _vocab_default

SKILL = {"main": "R_MAIN", "detail": "R_DETAIL", "vocab": "R_VOCAB", "inference": "R_INFER"}
SKILL_VI = {"R_MAIN": "Ý chính", "R_DETAIL": "Chi tiết", "R_VOCAB": "Từ trong ngữ cảnh", "R_INFER": "Suy luận"}
KIND_VI = {"main": "Ý chính", "detail": "Chi tiết", "vocab": "Nghĩa của từ", "inference": "Suy luận"}
LEVELS = ["A2", "B1", "B2"]


def reading_mastery(con: sqlite3.Connection, user_id: str, init: float) -> dict[str, float]:
    have = dict(con.execute("SELECT skill, p FROM reading_mastery WHERE user_id = ?", (user_id,)).fetchall())
    return {s: have.get(s, init) for s in SKILL.values()}


def default_level(con: sqlite3.Connection, user_id: str, settings: dict) -> str:
    lv = _vocab_default(con, user_id, settings["vocab"])
    return lv if lv in LEVELS else "A2"


def submit(con: sqlite3.Connection, user_id: str, reading_id: str, answers: dict[int, int], settings: dict) -> dict:
    p = passage(con, reading_id)
    if p is None:
        raise ValueError("Không có bài đọc này.")
    qs = p["questions"]
    ids = {q["id"] for q in qs}
    if set(answers) != ids:
        raise ValueError("Hãy trả lời đủ mọi câu của bài này.")
    if any(not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 3 for v in answers.values()):
        raise ValueError("Câu trả lời phải là một trong bốn phương án.")
    m = reading_mastery(con, user_id, float(settings["reading"]["init_mastery"]))
    first = dict(m)
    now, results = clock.now(), []
    with con:
        for q in qs:
            skill = SKILL[q["kind"]]
            correct = answers[q["id"]] == q["answer"]
            before = m[skill]
            m[skill] = after = bkt_update(before, correct, "mcq4", settings["bkt"])
            con.execute("INSERT INTO reading_attempt(user_id, reading_id, question_id, answer, correct, skill, "
                        "mastery_before, mastery_after, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                        (user_id, reading_id, q["id"], answers[q["id"]], int(correct), skill, before, after, now))
            results.append({"question_id": q["id"], "correct": correct, "answer": answers[q["id"]], "key": q["answer"],
                            "evidence": q["evidence"], "skill": skill})
        for skill in {SKILL[q["kind"]] for q in qs}:
            con.execute("INSERT INTO reading_mastery(user_id, skill, p, updated_at) VALUES (?,?,?,?) "
                        "ON CONFLICT(user_id, skill) DO UPDATE SET p = excluded.p, updated_at = excluded.updated_at",
                        (user_id, skill, m[skill], now))
    touched = {SKILL[q["kind"]] for q in qs}
    return {"results": results, "correct": sum(r["correct"] for r in results), "n": len(results),
            "mastery": {s: {"before": first[s], "after": m[s]} for s in SKILL.values() if s in touched}}


def history(con: sqlite3.Connection, user_id: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for rid, at, n, k in con.execute(
            "SELECT reading_id, created_at, COUNT(*), SUM(correct) FROM reading_attempt WHERE user_id = ? "
            "GROUP BY reading_id, created_at ORDER BY created_at", (user_id,)):
        prev = out.get(rid, {"times": 0})
        out[rid] = {"at": at, "n": n, "last_correct": k, "times": prev["times"] + 1}
    return out
