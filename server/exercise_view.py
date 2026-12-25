"""Dựng bài luyện cho giao diện: câu hỏi (KHÔNG có đáp án), kết quả sau khi nộp, ngữ cảnh cho trợ lý."""
import json
import sqlite3

from server.labels import kc_card, kcs_by_code
from src.bank.focus import has_focus
from src.bkt.evidence import correct_counts
from src.chat.context import FOCUS_VI, example_for_kc, exercise_context, format_answer, format_key, planner_reason
from src.chat.templates import exercise_suggestions
from src.ui_labels import kc_change, kc_level

TYPE_VI = {"choose": "Chọn câu viết đúng", "mcq4": "Chọn đáp án đúng", "fill": "Điền vào chỗ trống (___)",
           "fix": "Sửa lại câu cho đúng", "order": "Sắp xếp các câu thành đoạn văn"}


def type_label(ex: dict) -> str:
    return FOCUS_VI[ex["type"]] if has_focus(ex) else TYPE_VI[ex["type"]]


def source_label(src: dict) -> str:
    if src.get("corpus") == "own":
        return f"Từ bài viết của bạn (bài {src.get('essay_id', '?')})"
    if src.get("corpus"):
        names = {"wi": "Write & Improve (BEA-2019)", "fce": "FCE (BEA-2019)"}
        return f"Câu lỗi thật của người học — {names.get(src['corpus'], src['corpus'])}, bài {src.get('essay_id', '?')}"
    book = {"bissonnette": "Bissonnette, ESL Grammar The Way You Like It (CC BY-NC 4.0)",
            "british_council": "British Council LearnEnglish – Writing (dùng cá nhân)",
            "college_esl_writers": "College ESL Writers (CC BY-NC-SA 4.0)"}.get(src.get("book"), src.get("book"))
    detail = src.get("title") or src.get("section") or ""
    extra = f", {src['exercise']}" if src.get("exercise") else ""
    level = f" {src['level']}" if src.get("level") else ""
    return f"{book}{level} — {detail}{extra}".strip(" —")


def point_for(con: sqlite3.Connection, exercise_id: int) -> dict | None:
    """Điểm ngữ pháp của bài (bảng exercise_point), None nếu bài chưa được phân loại."""
    from src.grammar.points import points_by_id
    row = con.execute("SELECT point FROM exercise_point WHERE exercise_id = ?", (exercise_id,)).fetchone()
    return points_by_id().get(row[0]) if row else None


def reason(session, kc: str, agent: str, difficulty: float, m: float) -> str:
    return planner_reason(kc, agent, difficulty, m, session.goal_criteria, session.state.goals,
                          session.cfg["planner"].get("policy", "knowlp"), kcs=kcs_by_code(),
                          detour_from=session.state.current if agent == "S" else None)


def _tech(session, kc, agent, difficulty, m) -> dict:
    return {"kc": kc, "agent": agent, "difficulty": difficulty, "mastery": m,
            "reason": reason(session, kc, agent, difficulty, m),
            "policy": session.cfg["planner"].get("policy", "knowlp")}


def question_view(session, cur: dict, mastery: dict[str, float], ui: dict) -> dict:
    ex, kc = cur["exercise"], cur["kc"]
    return {"exercise_id": ex["id"], "step": cur["step"], "type": ex["type"], "type_label": type_label(ex),
            "prompt": ex["prompt"], "options": ex["options"],
            "skill": kc_card(kc, mastery.get(kc), correct_counts(session.con, session.user_id).get(kc, 0), session.cfg),
            "hinted": session.hinted, "source_label": source_label(json.loads(ex["source"] or "{}")),
            "tech": _tech(session, kc, cur["agent"], ex["difficulty"], mastery.get(kc, 0.0))}


def feedback_context(con: sqlite3.Connection, session, fb: dict) -> dict:
    ex = fb["exercise"]
    return exercise_context(ex, answer=fb["answer"], correct=fb["correct"], kcs=kcs_by_code(),
                            point=point_for(con, ex["id"]),
                            reason=reason(session, fb["kc"], fb["agent"], fb["difficulty"], fb["before"]),
                            example=example_for_kc(con, ex["kc"], ex["id"], seed=f"{session.path_id}:{fb['step']}"))


def review_base(con: sqlite3.Connection, user: str, fb: dict, ui: dict, settings: dict, is_last: bool) -> dict:
    """Phần chung của màn kết quả sau khi nộp (bài trong chặng và bài luyện thêm). Nấc "Vững" cần đủ câu đúng không
    gợi ý: số câu sau = hiện tại (bài vừa nộp là lượt mới nhất), trước = trừ bài vừa nộp nếu nó được tính."""
    ex = fb["exercise"]
    before, after = fb["before"], fb["after"]
    n_after = correct_counts(con, user).get(fb["kc"], 0)
    n_before = n_after - int(fb["correct"] and not fb["hinted"])
    delta = after - before
    return {"exercise_id": fb["exercise_id"], "step": fb["step"], "correct": fb["correct"], "type": ex["type"],
            "type_label": type_label(ex), "prompt": ex["prompt"], "options": ex["options"],
            "your_answer": format_answer(ex, fb["answer"]), "key": format_key(ex),
            "source_label": source_label(json.loads(ex["source"] or "{}")),
            "skill": kc_card(fb["kc"], after, n_after, settings),
            "mastery": {"before": before, "after": after, "delta": delta,
                        "change": kc_change(before, after, n_before, n_after, settings),
                        "level_before": kc_level(before, n_before, settings),
                        "level_after": kc_level(after, n_after, settings)},
            "hinted": fb["hinted"], "hint_weight": settings["chat"]["hint_weight"],
            "bkt_note": ("Mức nắm vững vẫn tăng nhẹ dù trả lời sai: mỗi lần luyện cũng là một cơ hội học."
                         if not fb["correct"] and delta > 0 else None),
            "is_last": is_last}


def review_view(con: sqlite3.Connection, session, fb: dict, ui: dict, settings: dict) -> dict:
    before, after = fb["before"], fb["after"]
    hint_weight = settings["chat"]["hint_weight"]
    ctx = feedback_context(con, session, fb)
    return {**review_base(con, session.user_id, fb, ui, settings, session.status == "done"),
            "suggestions": [{"label": lab, "intent": it} for lab, it in exercise_suggestions(ctx)],
            "tech": {**_tech(session, fb["kc"], fb["agent"], fb["difficulty"], before), "before": before,
                     "after": after, "bkt": settings["bkt"], "hint_weight": hint_weight}}


def chat_msg(m: dict) -> dict:
    return {"id": m["id"], "role": m["role"], "kind": m["kind"], "text": m["text"], "source": m["source"],
            "meta": m.get("meta")}


def feedback_for_step(con: sqlite3.Connection, session, step: int) -> dict | None:
    """Như PathSession.last_feedback nhưng cho một bước bất kỳ đã nộp của chặng."""
    from src.bkt.store import load_exercise
    row = con.execute(
        "SELECT a.*, e.answer AS key, e.type, e.difficulty, e.kc FROM attempt a "
        "JOIN exercise e ON e.id = a.exercise_id WHERE a.path_id = ? AND a.step = ? ORDER BY a.id DESC LIMIT 1",
        (session.path_id, step)).fetchone()
    if row is None:
        return None
    return {"exercise_id": row["exercise_id"], "kc": row["kc"], "agent": row["agent"], "step": row["step"],
            "correct": bool(row["correct"]), "key": json.loads(row["key"]), "type": row["type"],
            "difficulty": row["difficulty"], "before": row["mastery_before"], "after": row["mastery_after"],
            "answer": json.loads(row["answer"]) if row["answer"] is not None else None,
            "hinted": bool(row["hinted"]), "exercise": load_exercise(con, row["exercise_id"])}
