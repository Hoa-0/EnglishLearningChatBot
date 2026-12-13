"""Trò chuyện chung với trợ lý (trang /tutor): nhiều phiên mỗi người học, ngữ cảnh người học tổng hợp, cùng luồng
trả lời với khung trợ lý (server/chat_flow.py). Chỉ đọc trạng thái học; bài luyện xin trong chat đi qua drill."""
import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from server.chat_flow import essay_objects, run_turn
from server.corrections import corrections_view
from server.deps import get_bank, get_bot, get_con, get_kb_index_all, get_settings, get_user
from server.exercise_view import chat_msg
from server.schemas import TutorIn
from src.bkt.store import load_diag
from src.chat import store
from src.chat.context import learner_context, learner_context_text

router = APIRouter(prefix="/api/tutor")
NOT_FOUND = "Không tìm thấy cuộc trò chuyện này."


def _session(con, user, sid) -> dict:
    s = store.get_session(con, user, sid)
    if s is None:
        raise HTTPException(404, NOT_FOUND)
    return s


def _latest_diagnosed(con, user):
    return con.execute("SELECT e.* FROM essay e JOIN essay_diag d ON d.essay_id = e.id WHERE e.user_id = ? "
                       "ORDER BY e.id DESC LIMIT 1", (user,)).fetchone()


def _suggestions(ctx: dict) -> list[dict]:
    out = [{"label": "Mình nên ôn kỹ năng nào trước?", "intent": None}]
    if ctx["errors"]:
        out.append({"label": "Giải thích lỗi đầu tiên trong bài viết gần nhất", "intent": None})
    if ctx["weakest"]:
        out.append({"label": f"Cho mình bài luyện về {ctx['weakest'][0][1].lower()}", "intent": None})
    out.append({"label": "Khi nào dùng thì hiện tại hoàn thành?", "intent": None})
    return out


@router.get("/sessions")
def sessions(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con)):
    return {"sessions": store.list_sessions(con, user)}


@router.post("/sessions", status_code=201)
def create(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con)):
    """Phiên mới nhất còn trống (chưa có tin nhắn) thì dùng lại: bấm "mới" nhiều lần không sinh phiên rỗng."""
    latest = con.execute("SELECT id FROM chat_session WHERE user_id = ? ORDER BY rowid DESC LIMIT 1", (user,)).fetchone()
    if latest and con.execute("SELECT 1 FROM chat WHERE session_id = ? LIMIT 1", (latest[0],)).fetchone() is None:
        return {"session": store.get_session(con, user, latest[0])}
    return {"session": store.get_session(con, user, store.create_session(con, user))}


@router.get("/sessions/{sid}")
def get_one(sid: str, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
            settings: dict = Depends(get_settings), bot=Depends(get_bot)):
    s = _session(con, user, sid)
    row = _latest_diagnosed(con, user)
    edits = []
    if row is not None:
        corr = corrections_view(con, row, load_diag(con, row["id"]), settings)
        edits = corr["edits"] if corr else []
    ctx = learner_context(con, user, settings, edits=edits)
    return {"session": s, "messages": [chat_msg(m) for m in store.thread(con, user, "tutor", session_id=sid)],
            "suggestions": _suggestions(ctx), "mode": "llm" if bot.llm else "template"}


@router.post("/sessions/{sid}/messages")
def post_message(sid: str, body: TutorIn, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
                 bank=Depends(get_bank), settings: dict = Depends(get_settings), bot=Depends(get_bot),
                 index_all=Depends(get_kb_index_all)):
    _session(con, user, sid)
    question = body.question.strip()
    limit = int(settings["chat"]["max_question_chars"])
    if not question or len(question) > limit:
        raise HTTPException(422, f"Câu hỏi cần từ 1 đến {limit} ký tự.")
    row = _latest_diagnosed(con, user)
    objects, edits = [], []
    if row is not None:
        corr = corrections_view(con, row, load_diag(con, row["id"]), settings)
        edits = corr["edits"] if corr else []
        objects = essay_objects(con, row, settings)
    ctx = learner_context(con, user, settings, edits=edits)
    msgs = run_turn(con, user, "tutor", {"session_id": sid}, question, mode="tutor",
                    context_text=learner_context_text(ctx, int(settings["chat"]["context_max_chars"])),
                    objects=objects, answer_keys=ctx["answer_keys"], focus_index=body.focus_index,
                    bank=bank, bot=bot, settings=settings, index_all=index_all)
    return {"messages": msgs}
