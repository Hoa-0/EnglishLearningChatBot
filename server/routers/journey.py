"""Hành trình: chặng, bài luyện hiện tại, gợi ý, nộp đáp án, sang bài sau."""
import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from server.deps import get_bank, get_bot, get_con, get_settings, get_user
from server.exercise_view import chat_msg, feedback_context, question_view, review_view
from server.labels import card, kc_card, kcs_by_code
from server.locks import user_lock
from server.schemas import ExerciseRef, SubmitIn
from src import journey
from src.bkt.evidence import correct_counts
from src.bkt.store import get_mastery
from src.chat import store as chat_store
from src.chat import templates
from src.chat.context import exercise_context
from src.planner.session import PathSession

router = APIRouter(prefix="/api/journey")


def stage_summary(con, user: str, st: dict, settings: dict) -> dict:
    ui = settings["ui"]
    mastery, correct = get_mastery(con, user), correct_counts(con, user)
    kcs = kcs_by_code()
    cp = None
    if st["checkpoint_essay_id"] is not None:
        prog = journey.stage_progress(con, st["path_id"])
        cp = {"essay_id": st["checkpoint_essay_id"], "before": prog["before"], "after": prog["after"],
              "e_p": prog["e_p"]}
    return {"index": st["index"], "path_id": st["path_id"], "status": st["status"], "k": st["k"],
            "goal_criteria": st["goal_criteria"], "start_essay_id": st["start_essay_id"],
            "goal_skills": [kc_card(k, mastery.get(k), correct.get(k, 0), settings) for k in st["goal_kcs"]],
            "steps": [{"step": s["step"], "correct": s["correct"], "hinted": s["hinted"], "kc": s["kc"],
                       "label": card(s["kc"], None, ui)["label"], "type": s["type"],
                       "before": s["before"], "after": s["after"],
                       "criterion": kcs[s["kc"]]["criterion"]} for s in st["steps"]],
            "checkpoint": cp}


def _session(con, user, bank, settings) -> PathSession | None:
    return PathSession.load(con, user, bank=bank, settings=settings)


def _mode(s: PathSession | None) -> str:
    if s is None:
        return "none"
    if s.reviewing and s.last_feedback():
        return "review"
    return "question" if s.current() else "stage_done"


@router.post("/stages", status_code=201)
def start_stage(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
                bank=Depends(get_bank), settings: dict = Depends(get_settings)):
    with user_lock(user):
        return _start_stage_impl(user, con, bank, settings)


def _start_stage_impl(user, con, bank, settings):
    try:
        journey.start_stage(con, user, bank=bank, settings=settings)
    except ValueError as e:
        raise HTTPException(409, str(e))
    return {"stage": stage_summary(con, user, journey.stages(con, user, settings=settings)[-1], settings)}


@router.get("")
def get_journey(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
                settings: dict = Depends(get_settings)):
    return {"phase": journey.phase(con, user),
            "stages": [stage_summary(con, user, st, settings) for st in journey.stages(con, user, settings)]}


@router.get("/current")
def get_current(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
                bank=Depends(get_bank), settings: dict = Depends(get_settings)):
    s = _session(con, user, bank, settings)
    mode = _mode(s)
    out = {"mode": mode, "question": None, "review": None, "chat": [],
           "progress": {"step": s.step if s else 0, "k": s.k if s else settings["planner"]["path_length"]}}
    if mode == "question":
        cur = s.current()
        out["question"] = question_view(s, cur, get_mastery(con, user), settings["ui"])
        step = cur["step"]
    elif mode == "review":
        fb = s.last_feedback()
        out["review"] = review_view(con, s, fb, settings["ui"], settings)
        step = fb["step"]
    else:
        return out
    out["chat"] = [chat_msg(m) for m in chat_store.thread(con, user, "path", path_id=s.path_id, step=step)]
    return out


def _pending(s: PathSession | None, exercise_id: int) -> dict:
    if s is None or s.status != "active" or s.pending[0] is None:
        raise HTTPException(409, "Không có bài luyện nào đang chờ trả lời.")
    if s.reviewing:
        raise HTTPException(409, "Bài này đã được nộp; hãy bấm “Câu tiếp theo”.")
    if s.pending[0] != exercise_id:
        raise HTTPException(409, "Bài luyện đã thay đổi; hãy tải lại trang.")
    return s.current()


@router.post("/hint")
def hint(body: ExerciseRef, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
         bank=Depends(get_bank), settings: dict = Depends(get_settings), bot=Depends(get_bot)):
    with user_lock(user):
        return _hint_impl(body, user, con, bank, settings, bot)


def _hint_impl(body, user, con, bank, settings, bot):
    s = _session(con, user, bank, settings)
    cur = _pending(s, body.exercise_id)
    where = {"path_id": s.path_id, "step": cur["step"], "exercise_id": body.exercise_id}
    old = [m for m in chat_store.thread(con, user, "path", path_id=s.path_id, step=cur["step"])
           if m["kind"] == "hint" and m["role"] == "assistant"]
    if s.hinted and old:                                       # đã xin gợi ý: trả lại gợi ý cũ
        return {"text": old[-1]["text"], "source": old[-1]["source"]}
    ctx = exercise_context(cur["exercise"], reveal=False, kcs=kcs_by_code())
    try:
        text, src = bot.hint(ctx)
    except Exception:                                          # trợ lý lỗi bất ngờ: vẫn có gợi ý mẫu
        text, src = templates.safe_hint(ctx), "template"
    s.hint()
    chat_store.add_message(con, user, "path", "user", "hint", "Cho tôi một gợi ý.", **where)
    chat_store.add_message(con, user, "path", "assistant", "hint", text, source=src, **where)
    return {"text": text, "source": src}


@router.post("/submit")
def submit(body: SubmitIn, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
           bank=Depends(get_bank), settings: dict = Depends(get_settings), bot=Depends(get_bot)):
    with user_lock(user):
        return _submit_impl(body, user, con, bank, settings, bot)


def _submit_impl(body, user, con, bank, settings, bot):
    s = _session(con, user, bank, settings)
    cur = _pending(s, body.exercise_id)
    try:
        fb = s.submit(body.answer)
    except (TypeError, ValueError, IndexError) as e:
        raise HTTPException(422, f"Câu trả lời không hợp lệ cho dạng bài này ({e}).")
    if not fb["correct"]:                                      # trả lời sai: tự giải thích trong khung trợ lý
        ctx = feedback_context(con, s, fb)
        try:
            text, src = bot.explain(ctx)
        except Exception:
            text, src = templates.explain(ctx), "template"
        chat_store.add_message(con, user, "path", "assistant", "explain", text, source=src,
                               path_id=s.path_id, step=cur["step"], exercise_id=body.exercise_id)
    return review_view(con, s, fb, settings["ui"], settings)


@router.post("/next")
def next_(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
          bank=Depends(get_bank), settings: dict = Depends(get_settings)):
    with user_lock(user):
        return _next__impl(user, con, bank, settings)


def _next__impl(user, con, bank, settings):
    s = _session(con, user, bank, settings)
    if s is not None:
        s.next()
    return {"mode": _mode(s)}
