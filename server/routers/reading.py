"""Đọc hiểu: chọn cấp, danh sách bài có câu hỏi, đọc bài (câu hỏi không kèm đáp án), nộp bài → kết quả + BKT kỹ năng đọc.
Câu hỏi do Qwen sinh, đã qua kiểm tra tự trả lời; trang luôn gắn nhãn."""
import sqlite3

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from server.deps import get_con, get_settings, get_user
from server.locks import user_lock
from src.reading.hard_words import hard_words
from src.reading.session import KIND_VI, LEVELS, SKILL_VI, default_level, history, reading_mastery, submit
from src.reading.store import passage, passages
from src.ui_labels import mastery_level

router = APIRouter(prefix="/api/reading")
LABEL = "Câu hỏi do mô hình sinh, đã qua kiểm tra tự động (trả lời đúng khi có bài, không đoán được khi không có bài)."


class SubmitBody(BaseModel):
    answers: dict[str, int]


def _min(settings) -> int:
    return int(settings["reading"]["min_questions"])


@router.get("/levels")
def levels(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
           settings: dict = Depends(get_settings)):
    h = history(con, user)
    out = []
    for lv in LEVELS:
        ps = passages(con, lv, _min(settings))
        out.append({"level": lv, "passages": len(ps), "read": sum(1 for p in ps if p["id"] in h)})
    return {"default": default_level(con, user, settings), "levels": out}


@router.get("/passages")
def list_passages(level: str, page: int = 1, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
                  settings: dict = Depends(get_settings)):
    if level not in LEVELS:
        raise HTTPException(400, f"Cấp phải là một trong {', '.join(LEVELS)}.")
    h = history(con, user)
    ps = sorted(passages(con, level, _min(settings)), key=lambda p: (p["id"] in h, p["id"]))
    size = int(settings["reading"]["page_size"])
    page = max(page, 1)
    items = [{**p, "last": {"correct": h[p["id"]]["last_correct"], "n": h[p["id"]]["n"]} if p["id"] in h else None}
             for p in ps[(page - 1) * size: page * size]]
    return {"items": items, "total": len(ps), "page": page, "page_size": size}


def _passage_or_404(con, rid, settings) -> dict:
    p = passage(con, rid)
    if p is None or len(p["questions"]) < _min(settings):
        raise HTTPException(404, "Bài đọc này chưa có câu hỏi.")
    return p


@router.get("/passages/{rid}")
def get_passage(rid: str, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
                settings: dict = Depends(get_settings)):
    p = _passage_or_404(con, rid, settings)
    return {"id": p["id"], "title": p["title"], "cefr": p["cefr"], "text": p["text"], "source": p["source"],
            "license": p["license"], "label": LABEL,
            "questions": [{"id": q["id"], "kind": q["kind"], "kind_label": KIND_VI[q["kind"]], "question": q["question"],
                           "options": q["options"]} for q in p["questions"]],
            "hard_words": hard_words(con, p["text"], p["cefr"], int(settings["reading"]["max_hard_words"]))}


@router.post("/passages/{rid}/submit")
def submit_passage(rid: str, body: SubmitBody, user: str = Depends(get_user),
                   con: sqlite3.Connection = Depends(get_con), settings: dict = Depends(get_settings)):
    _passage_or_404(con, rid, settings)
    try:
        answers = {int(k): v for k, v in body.answers.items()}
    except ValueError:
        raise HTTPException(422, "Mã câu hỏi không hợp lệ.")
    with user_lock(user):
        try:
            res = submit(con, user, rid, answers, settings)
        except ValueError as e:
            raise HTTPException(422, str(e))
    ui = settings["ui"]
    res["skills"] = [{"skill": s, "label": SKILL_VI[s], **v, "level_after": mastery_level(v["after"], ui)}
                     for s, v in res["mastery"].items()]
    return res


def reading_progress(con: sqlite3.Connection, user: str, settings: dict) -> dict:
    h = history(con, user)
    by_level: dict[str, int] = {}
    for rid, cefr in con.execute("SELECT id, cefr FROM kb_item WHERE kind = 'reading'"):
        if rid in h:
            by_level[cefr] = by_level.get(cefr, 0) + 1
    m = reading_mastery(con, user, float(settings["reading"]["init_mastery"]))
    seen = {r[0] for r in con.execute("SELECT DISTINCT skill FROM reading_attempt WHERE user_id = ?", (user,))}
    return {"read": len(h), "by_level": by_level,
            "skills": [{"skill": s, "label": SKILL_VI[s], "p": p, "level": mastery_level(p, settings["ui"]),
                        "practiced": s in seen} for s, p in m.items()]}
