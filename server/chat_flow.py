"""Một lượt hỏi tự do qua luồng trả lời chung (src/chat/tutor.py), dùng chung cho khung trợ lý (/api/chat) và trang
trò chuyện (/api/tutor): dựng đối tượng trên màn hình, gọi respond, mở lượt luyện khi người học xin bài, lưu tin
nhắn + tiêu điểm, tóm tắt lượt cũ."""
import sqlite3

from server.corrections import corrections_view
from server.exercise_view import chat_msg
from src.bkt.store import load_diag, load_exercise
from src.chat import store
from src.chat.context import _key_values
from src.chat.intent import load_rules
from src.chat.refs import ChatObject, edit_objects
from src.chat.tutor import maybe_summarize, respond
from src.config import load_kcs
from src.drill import DrillSession


def essay_objects(con: sqlite3.Connection, row, settings: dict) -> list[ChatObject]:
    """Chỉnh sửa của bài viết theo đúng thứ tự (và số) đang hiện trên trang kết quả."""
    corr = corrections_view(con, row, load_diag(con, row["id"]), settings)
    edits = corr["edits"] if corr else []
    return edit_objects(row["text"], edits, {k["code"]: k for k in load_kcs()})


def exercise_objects(ctx: dict) -> list[ChatObject]:
    return [ChatObject(n=None, kind="exercise", kc=ctx.get("kc"), label="bài đang xem", ctx=ctx)]


def pending_answer_keys(con: sqlite3.Connection, user: str) -> list[str]:
    """Đáp án của mọi bài đang chờ chưa nộp (chặng, luyện thêm — kể cả lượt mở trong chat —, bài kiểm tra đầu vào,
    lượt ôn): lời Qwen
    chứa các chuỗi này bị thay bằng câu mẫu, ở mọi mạch hội thoại."""
    keys = []
    for (ex_id,) in con.execute(
            "SELECT pending_exercise_id FROM path WHERE user_id = ? AND status = 'active' "
            "AND pending_exercise_id IS NOT NULL UNION "
            "SELECT pending_exercise_id FROM drill WHERE user_id = ? AND status = 'active' AND reviewing = 0 "
            "AND pending_exercise_id IS NOT NULL UNION "
            "SELECT pending_exercise_id FROM quiz WHERE user_id = ? AND status = 'active' AND reviewing = 0 "
            "AND pending_exercise_id IS NOT NULL", (user, user, user)):
        keys += _key_values(load_exercise(con, ex_id))
    return keys


def run_turn(con: sqlite3.Connection, user: str, page: str, where: dict, question: str, *, mode: str,
             context_text: str, objects: list[ChatObject], answer_keys: list[str], focus_index: int | None,
             bank, bot, settings: dict, index_all) -> list[dict]:
    keys = {k: v for k, v in where.items() if k != "exercise_id"}
    thread = store.thread_key(page, **keys)
    history = [{"role": m["role"], "text": m["text"]} for m in store.thread(con, user, page, **keys)]
    mem = store.get_memory(con, thread)
    focus = focus_index if focus_index is not None else (mem["focus"] or {}).get("n")
    answer_keys = list(dict.fromkeys([*answer_keys, *pending_answer_keys(con, user)]))
    try:
        reply = respond(question, mode=mode, user_id=user, context_text=context_text, objects=objects, focus=focus,
                        history=history, summary=mem["summary"], answer_keys=answer_keys, con=con,
                        index_all=index_all, bot=bot, settings=settings, rules=load_rules(),
                        focus_explicit=focus_index is not None)
    except Exception:                                    # luồng lỗi bất ngờ: không làm hỏng khung chat
        from src.chat import templates
        from src.chat.tutor import Reply
        reply = Reply(templates.NO_LLM_FREE, "template", {"intent": None}, focus)
    text, meta = reply.text, dict(reply.meta)
    action = meta.pop("action", None)
    if action and action.get("type") == "drill":
        try:
            d = DrillSession.start(con, user, action["kc"], bank=bank, settings=settings, exclude_ambiguous=True)
            meta["drill"] = {"drill_id": d.id, "kc": d.kc, "resumed": d.resumed}
            if d.resumed and d.kc != action["kc"]:
                text += ("\n\nBạn đang có một lượt luyện kỹ năng khác chưa xong, mình mở lại lượt đó; làm xong "
                         "rồi xin bài mới nhé.")
        except ValueError as e:
            text = str(e)
    u = store.add_message(con, user, page, "user", "free", question, **where)
    a = store.add_message(con, user, page, "assistant", "free", text, source=reply.source, meta=meta, **where)
    store.save_memory(con, user, thread, focus={"n": reply.focus} if reply.focus is not None else None)
    if page == "tutor":
        store.touch_session(con, where["session_id"], question, int(settings["chat"]["session_title_chars"]))
    try:
        maybe_summarize(con, user, thread, store.thread(con, user, page, **keys), bot, settings)
    except Exception:                                    # tóm tắt là phụ: lỗi thì lần sau thử lại
        pass
    return [chat_msg({"id": u, "role": "user", "kind": "free", "text": question, "source": None, "meta": None}),
            chat_msg({"id": a, "role": "assistant", "kind": "free", "text": text, "source": reply.source,
                      "meta": meta})]
