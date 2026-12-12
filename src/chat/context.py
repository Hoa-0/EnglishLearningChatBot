"""Tạo ngữ cảnh cá nhân hóa từ chẩn đoán, mastery và lộ trình hiện có.

Không gửi đáp án của bài tập đang chờ khi người học xin gợi ý. Đáp án chỉ được đưa vào
ngữ cảnh của chế độ giải thích một lượt làm bài đã hoàn tất.
"""
import json
import sqlite3


def build_learning_context(
    con: sqlite3.Connection, user_id: str, intent: str = "question"
) -> dict:
    """Tạo ngữ cảnh nhỏ, có cấu trúc; không đưa ID/tên định danh người học vào prompt."""
    context: dict = {"latest_essay": None, "diagnosis": None, "mastery": [],
                     "weakest_kcs": [], "learning_path": None, "current_exercise": None,
                     "last_attempt": None}

    essay = con.execute(
        "SELECT * FROM essay WHERE user_id = ? ORDER BY id DESC LIMIT 1", (user_id,)
    ).fetchone()
    if essay:
        row = dict(essay)
        score_keys = ("cohesion", "syntax", "vocabulary", "phraseology", "grammar", "conventions")
        context["latest_essay"] = {
            "round": row.get("round"),
            "prompt": row.get("prompt"),
            "word_count": row.get("word_count"),
            "scores": {key: row.get(key) for key in score_keys},
            "text_excerpt": (row.get("text") or "")[:2500],
        }

    # Giữ chẩn đoán của bài có chẩn đoán gần nhất kể cả khi người học đã nộp bài viết lại.
    diag_row = con.execute(
        "SELECT d.data FROM essay_diag d JOIN essay e ON e.id = d.essay_id "
        "WHERE e.user_id = ? ORDER BY e.id DESC LIMIT 1", (user_id,)
    ).fetchone()
    if diag_row:
        diag = json.loads(diag_row["data"])
        edits = []
        for edit in (diag.get("edits") or [])[:12]:
            edits.append({key: edit.get(key) for key in
                          ("sentence", "kc", "type", "orig", "correction")})
        context["diagnosis"] = {
            "error_counts_by_kc": diag.get("counts", {}),
            "errors": edits,
            "word_count": diag.get("n_words"),
        }

    mastery_rows = con.execute(
        "SELECT m.kc, m.p, k.name, k.cefr, k.description "
        "FROM mastery m JOIN kc k ON k.code = m.kc "
        "WHERE m.user_id = ? ORDER BY m.p ASC, m.kc ASC", (user_id,)
    ).fetchall()
    mastery = [{
        "kc": r["kc"], "name": r["name"], "cefr": r["cefr"],
        "mastery": round(float(r["p"]), 3), "description": r["description"] or "",
    } for r in mastery_rows]
    context["mastery"] = mastery
    context["weakest_kcs"] = mastery[:5]

    path = con.execute(
        "SELECT id, status, step, k, pending_exercise_id, pending_kc, pending_agent "
        "FROM path WHERE user_id = ? ORDER BY rowid DESC LIMIT 1", (user_id,)
    ).fetchone()
    if path:
        context["learning_path"] = {
            "status": path["status"], "completed_steps": path["step"],
            "planned_steps": path["k"], "target_kc": path["pending_kc"],
            "agent": path["pending_agent"],
        }
        if path["status"] == "active" and path["pending_exercise_id"] is not None:
            ex = con.execute(
                "SELECT id, kc, type, prompt, options, difficulty, cefr "
                "FROM exercise WHERE id = ?", (path["pending_exercise_id"],)
            ).fetchone()
            if ex:
                context["current_exercise"] = {
                    "kc": ex["kc"], "type": ex["type"], "prompt": ex["prompt"],
                    "options": json.loads(ex["options"]) if ex["options"] else None,
                    "difficulty": ex["difficulty"], "cefr": ex["cefr"],
                    "step": int(path["step"]) + 1,
                }

    attempt = con.execute(
        "SELECT a.answer AS learner_answer, a.correct, a.step, e.kc, e.type, e.prompt, e.answer AS answer_key "
        "FROM attempt a JOIN exercise e ON e.id = a.exercise_id "
        "WHERE a.user_id = ? ORDER BY a.id DESC LIMIT 1", (user_id,)
    ).fetchone()
    if attempt:
        last_attempt = {
            "kc": attempt["kc"], "type": attempt["type"], "prompt": attempt["prompt"],
            "learner_answer": json.loads(attempt["learner_answer"]) if attempt["learner_answer"] else None,
            "correct": bool(attempt["correct"]), "step": attempt["step"],
        }
        if intent in {"explain", "review"}:
            last_attempt["answer_key"] = json.loads(attempt["answer_key"])
        context["last_attempt"] = last_attempt

    return context
