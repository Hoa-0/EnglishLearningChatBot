"""Trợ lý giải thích (MR6) theo ngữ cảnh: một bài luyện của chặng hiện tại, hoặc một bài viết. Chỉ đọc trạng thái
và ghi bảng chat — không đổi mastery hay lộ trình."""
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query

from server.chat_flow import essay_objects, exercise_objects, run_turn
from server.deps import get_bank, get_bot, get_con, get_kb_index_all, get_settings, get_user
from server.essay_view import essay_kind, scores_of
from server.exercise_view import chat_msg, feedback_context, feedback_for_step
from server.labels import kcs_by_code
from server.schemas import ChatIn
from src import journey
from src.bkt.evidence import correct_counts
from src.bkt.store import get_mastery, load_diag
from src.chat import store as chat_store
from src.chat import templates
from src.chat.context import context_text, essay_context, essay_text
from src.planner.goals import select_goals
from src.planner.session import PathSession

router = APIRouter(prefix="/api/chat")
MAX_QUESTION = 500


class Thread:
    """Một mạch hội thoại: nơi lưu tin (page + khóa), ngữ cảnh cho trợ lý, câu hỏi gợi ý, có cho hỏi tự do không."""

    def __init__(self, page, where, ctx, suggestions, free_allowed, essay, row=None):
        self.page, self.where, self.ctx = page, where, ctx
        self.suggestions, self.free_allowed, self.essay = suggestions, free_allowed, essay
        self.row = row                                         # bài viết (mạch bài viết): để dựng đối tượng đánh số


def _exercise_thread(con, user, step, bank, settings) -> Thread:
    if step is None:
        raise HTTPException(422, "Thiếu số thứ tự bài luyện (step).")
    s = PathSession.load(con, user, bank=bank, settings=settings)
    if s is None:
        raise HTTPException(404, "Chưa có chặng luyện tập nào.")
    fb = feedback_for_step(con, s, step)
    where = {"path_id": s.path_id, "step": step}
    if fb is None:                                            # bài chưa nộp: chỉ xem tin gợi ý, không hỏi
        return Thread("path", where, None, [], False, False)
    ctx = feedback_context(con, s, fb)
    where["exercise_id"] = fb["exercise_id"]
    return Thread("path", where, ctx, templates.exercise_suggestions(ctx), True, False)


def _essay_thread(con, user, essay_id, settings) -> Thread:
    if essay_id is None:
        raise HTTPException(422, "Thiếu mã bài viết (essay_id).")
    row = con.execute("SELECT * FROM essay WHERE id = ? AND user_id = ?", (essay_id, user)).fetchone()
    if row is None:
        raise HTTPException(404, "Không tìm thấy bài viết này trong hồ sơ của bạn.")
    mastery = get_mastery(con, user)
    threshold = settings["goals"]["score_threshold"]
    kcs = kcs_by_code()
    if essay_kind(row) == "checkpoint":
        st = next(x for x in journey.stages(con, user, settings) if x["path_id"] == row["path_id"])
        first = con.execute("SELECT * FROM essay WHERE id = ?", (st["start_essay_id"],)).fetchone() or row
        ctx = essay_context(dict(first), scores_of(first), mastery, st["goal_criteria"], st["goal_kcs"],
                            diag=load_diag(con, first["id"]), second=dict(row), second_scores=scores_of(row),
                            threshold=threshold, kcs=kcs)
        page, sugg = "rewrite", templates.rewrite_suggestions(ctx)
    else:
        scores = scores_of(row)
        crit, goals = select_goals(scores, mastery, settings=settings,
                                   correct=correct_counts(con, user)) if mastery else ([], [])
        ctx = essay_context(dict(row), scores, mastery, crit, goals, diag=load_diag(con, row["id"]),
                            threshold=threshold, kcs=kcs)
        page, sugg = "diagnose", templates.diagnose_suggestions(ctx)
    return Thread(page, {"essay_id": essay_id}, ctx, sugg, True, True, row)


def _thread(con, user, context, step, essay_id, bank, settings) -> Thread:
    if context == "exercise":
        return _exercise_thread(con, user, step, bank, settings)
    if context == "essay":
        return _essay_thread(con, user, essay_id, settings)
    raise HTTPException(422, "Ngữ cảnh trợ lý phải là “exercise” hoặc “essay”.")


def _messages(con, user, t: Thread) -> list[dict]:
    keys = {k: v for k, v in t.where.items() if k != "exercise_id"}
    return [chat_msg(m) for m in chat_store.thread(con, user, t.page, **keys)]


@router.get("")
def get_chat(context: str = Query(...), step: int | None = None, essay_id: int | None = None,
             user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con), bank=Depends(get_bank),
             settings: dict = Depends(get_settings), bot=Depends(get_bot)):
    t = _thread(con, user, context, step, essay_id, bank, settings)
    return {"messages": _messages(con, user, t),
            "suggestions": [{"label": lab, "intent": it} for lab, it in t.suggestions],
            "free_allowed": t.free_allowed, "mode": "llm" if bot.llm else "template"}


@router.post("")
def post_chat(body: ChatIn, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
              bank=Depends(get_bank), settings: dict = Depends(get_settings), bot=Depends(get_bot),
              index_all=Depends(get_kb_index_all)):
    question = body.question.strip()
    limit = int(settings["chat"].get("max_question_chars", MAX_QUESTION))
    if not question or len(question) > limit:
        raise HTTPException(422, f"Câu hỏi cần từ 1 đến {limit} ký tự.")
    t = _thread(con, user, body.context, body.step, body.essay_id, bank, settings)
    if not t.free_allowed:
        raise HTTPException(409, "Hãy nộp đáp án trước, rồi hỏi trợ lý về bài này.")
    if not body.intent:                                       # hỏi tự do: luồng trả lời chung
        if t.essay:
            objects, text = essay_objects(con, t.row, settings), essay_text(t.ctx)
        else:
            objects, text = exercise_objects(t.ctx), context_text(t.ctx)
        msgs = run_turn(con, user, t.page, t.where, question, mode="essay" if t.essay else "exercise",
                        context_text=text, objects=objects, answer_keys=[], focus_index=body.focus_index,
                        bank=bank, bot=bot, settings=settings, index_all=index_all)
        return {"messages": msgs}
    history = [{"role": m["role"], "text": m["text"]} for m in _messages(con, user, t)]
    try:
        if body.intent:
            text, src = bot.ask_intent(body.intent, t.ctx, question, essay=t.essay)
        else:
            text, src = bot.ask(question, t.ctx, history, essay=t.essay)
    except Exception:                                         # trợ lý lỗi bất ngờ: trả lời mẫu
        fn = templates.answer_essay if t.essay else templates.answer_exercise
        text, src = (fn(body.intent, t.ctx) if body.intent else templates.NO_LLM_FREE), "template"
    u = chat_store.add_message(con, user, t.page, "user", "free", question, **t.where)
    a = chat_store.add_message(con, user, t.page, "assistant", "free", text, source=src, **t.where)
    return {"messages": [{"id": u, "role": "user", "kind": "free", "text": question, "source": None, "meta": None},
                         {"id": a, "role": "assistant", "kind": "free", "text": text, "source": src, "meta": None}]}
