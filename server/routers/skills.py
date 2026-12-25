"""Kỹ năng của tôi: 14 kỹ năng nhóm theo 6 tiêu chí, kèm số bài đã làm, tỉ lệ đúng gần đây, lỗi gần đây."""
import sqlite3

from fastapi import APIRouter, Depends

from server.analysis import practice_kcs
from server.deps import get_con, get_settings, get_user
from server.labels import CRIT_VI, kc_card
from src.bkt.evidence import correct_counts
from src.bkt.store import get_mastery, load_diag
from src.config import load_criteria, load_kcs
from src.kb.store import reviewed_kcs

router = APIRouter(prefix="/api/skills")
RECENT = 10          # số lần làm gần nhất để tính tỉ lệ đúng
MAX_ERRORS = 3


@router.get("")
def skills(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
           settings: dict = Depends(get_settings)):
    mastery, correct = get_mastery(con, user), correct_counts(con, user)
    attempts: dict[str, list[int]] = {}
    for kc, ok in con.execute(
            "SELECT e.kc, a.correct FROM attempt a JOIN exercise e ON e.id = a.exercise_id "
            "WHERE a.user_id = ? ORDER BY a.id DESC", (user,)):
        attempts.setdefault(kc, []).append(ok)
    row = con.execute("SELECT d.essay_id FROM essay_diag d JOIN essay e ON e.id = d.essay_id "
                      "WHERE e.user_id = ? ORDER BY e.id DESC LIMIT 1", (user,)).fetchone()
    errors: dict[str, list[dict]] = {}
    for e in (load_diag(con, row[0]) or {}).get("edits", []) if row else []:
        if e.get("kc") and len(errors.setdefault(e["kc"], [])) < MAX_ERRORS:
            errors[e["kc"]].append({"orig": e["orig"], "correction": e["correction"]})
    cards, practice = reviewed_kcs(con), practice_kcs(con)
    groups = []
    for c in load_criteria():
        items = []
        for k in (k for k in load_kcs() if k["criterion"] == c):
            a = attempts.get(k["code"], [])
            recent = a[:RECENT]
            items.append({**kc_card(k["code"], mastery.get(k["code"]), correct.get(k["code"], 0), settings), "p": mastery.get(k["code"]),
                          "attempts": len(a), "recent_accuracy": sum(recent) / len(recent) if recent else None,
                          "recent_errors": errors.get(k["code"], []), "grammar_card": k["code"] in cards,
                          "practice_available": k["code"] in practice})
        groups.append({"criterion": c, "label": CRIT_VI[c], "skills": items})
    return {"groups": groups}
