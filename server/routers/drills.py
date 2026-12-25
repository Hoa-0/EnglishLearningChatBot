"""Luyện thêm theo kỹ năng: mở lượt, bài hiện tại, gợi ý, nộp, sang bài sau. Không có trợ lý hội thoại: sau khi
nộp, màn kết quả kèm lời giải thích mẫu (đáp án, chỗ sửa, quy tắc). Không đụng chặng đang học."""
import json
import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from server.deps import get_bank, get_bot, get_con, get_settings, get_user
from server.exercise_view import point_for, review_base, source_label, type_label
from server.labels import kc_card, kcs_by_code
from server.locks import user_lock
from server.schemas import DrillIn, ExerciseRef, SubmitIn
from src.bkt.evidence import correct_counts
from src.bkt.store import get_mastery
from src.chat import templates
from src.chat.context import example_for_kc, exercise_context
from src.drill import DrillSession
from src.grammar.points import points_by_id
from src.ui_labels import kc_level

router = APIRouter(prefix="/api/drills")


def _drill(d: DrillSession) -> dict:
    point = points_by_id().get(d.point) if d.point else None          # luyện theo điểm ngữ pháp
    return {"id": d.id, "kc": d.kc, "status": d.status, "step": d.step, "k": d.k, "point": d.point,
            "point_name": point["name_vi"] if point else None}


def _mode(d: DrillSession | None) -> str:
    if d is None:
        return "none"
    if d.reviewing and d.last_feedback():
        return "review"
    return "question" if d.current() else "done"


def _question(d: DrillSession, cur: dict, mastery: dict, ui: dict) -> dict:
    ex = cur["exercise"]
    return {"exercise_id": ex["id"], "step": cur["step"], "type": ex["type"], "type_label": type_label(ex),
            "prompt": ex["prompt"], "options": ex["options"],
            "skill": kc_card(d.kc, mastery.get(d.kc), correct_counts(d.con, d.user_id).get(d.kc, 0), d.cfg),
            "hinted": d.hinted, "source_label": source_label(json.loads(ex["source"] or "{}")),
            "tech": {"kc": d.kc, "difficulty": ex["difficulty"], "mastery": mastery.get(d.kc)}}


def _review(con, d: DrillSession, fb: dict, settings: dict) -> dict:
    ex = fb["exercise"]
    ctx = exercise_context(ex, answer=fb["answer"], correct=fb["correct"], kcs=kcs_by_code(), point=point_for(con, ex["id"]),
                           example=example_for_kc(con, ex["kc"], ex["id"], seed=f"{d.id}:{fb['step']}"))
    return {**review_base(con, d.user_id, fb, settings["ui"], settings, d.status == "done"), "explain": templates.explain(ctx),
            "tech": {"kc": fb["kc"], "difficulty": fb["difficulty"], "before": fb["before"], "after": fb["after"],
                     "bkt": settings["bkt"], "hint_weight": settings["chat"]["hint_weight"]}}


def _summary(d: DrillSession, ui: dict) -> dict:
    s = d.summary()
    n_after = correct_counts(d.con, d.user_id).get(d.kc, 0)
    n_before = n_after - sum(1 for x in d.history() if x["correct"] and not x["hinted"])
    return {**s, "skill": kc_card(d.kc, s["after"], n_after, d.cfg),
            "level_before": kc_level(s["before"], n_before, d.cfg) if s["before"] is not None else None,
            "level_after": kc_level(s["after"], n_after, d.cfg) if s["after"] is not None else None}


def _load(con, user, bank, settings) -> DrillSession | None:
    return DrillSession.load(con, user, bank, settings)


@router.post("", status_code=201)
def start(body: DrillIn, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
          bank=Depends(get_bank), settings: dict = Depends(get_settings)):
    if body.kc not in kcs_by_code():
        raise HTTPException(422, "Kỹ năng không tồn tại.")
    with user_lock(user):
        try:
            d = DrillSession.start(con, user, body.kc, bank, settings)
        except ValueError as e:
            raise HTTPException(409, str(e))
        return {"drill": _drill(d), "resumed": d.resumed}


@router.get("/current")
def get_current(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
                bank=Depends(get_bank), settings: dict = Depends(get_settings)):
    ui = settings["ui"]
    d = _load(con, user, bank, settings)
    mode = _mode(d)
    out = {"mode": mode, "drill_id": d.id if d else None, "question": None, "review": None, "summary": None,
           "kc": d.kc if d else None,
           "skill": None, "progress": {"step": d.step if d else 0,
                                       "k": d.k if d else settings["analysis"]["drill_length"]}}
    if d is None:
        return out
    mastery = get_mastery(con, user)
    out["skill"] = kc_card(d.kc, mastery.get(d.kc), correct_counts(con, user).get(d.kc, 0), settings)
    out.update({k: v for k, v in _drill(d).items() if k in ("point", "point_name")})
    if mode == "question":
        out["question"] = _question(d, d.current(), mastery, ui)
    elif mode == "review":
        out["review"] = _review(con, d, d.last_feedback(), settings)
    if d.status == "done":
        out["summary"] = _summary(d, ui)
    return out


def _pending(d: DrillSession | None, exercise_id: int) -> dict:
    if d is None or d.status != "active" or d.pending is None:
        raise HTTPException(409, "Không có bài luyện thêm nào đang chờ trả lời.")
    if d.reviewing:
        raise HTTPException(409, "Bài này đã được nộp; hãy bấm “Câu tiếp theo”.")
    if d.pending != exercise_id:
        raise HTTPException(409, "Bài luyện đã thay đổi; hãy tải lại trang.")
    return d.current()


@router.post("/hint")
def hint(body: ExerciseRef, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
         bank=Depends(get_bank), settings: dict = Depends(get_settings), bot=Depends(get_bot)):
    with user_lock(user):
        d = _load(con, user, bank, settings)
        cur = _pending(d, body.exercise_id)
        ctx = exercise_context(cur["exercise"], reveal=False, kcs=kcs_by_code())
        try:
            text, src = bot.hint(ctx)
        except Exception:
            text, src = templates.safe_hint(ctx), "template"
        d.hint()
        return {"text": text, "source": src}


@router.post("/submit")
def submit(body: SubmitIn, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
           bank=Depends(get_bank), settings: dict = Depends(get_settings)):
    with user_lock(user):
        d = _load(con, user, bank, settings)
        _pending(d, body.exercise_id)
        try:
            fb = d.submit(body.answer)
        except (TypeError, ValueError, IndexError) as e:
            raise HTTPException(422, f"Câu trả lời không hợp lệ cho dạng bài này ({e}).")
        return _review(con, d, fb, settings)


@router.post("/next")
def next_(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
          bank=Depends(get_bank), settings: dict = Depends(get_settings)):
    with user_lock(user):
        d = _load(con, user, bank, settings)
        if d is not None:
            d.next()
        return {"mode": _mode(d)}
