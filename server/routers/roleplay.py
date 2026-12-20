"""Thực hành hội thoại đóng vai (trang /roleplay, P3 phần B). Cần máy phục vụ: Qwen gốc đóng vai và trả lời câu hỏi
phụ, Qwen + LoRA tìm lỗi từng lượt (như bài viết). Lỗi ghi sổ lỗi, không đổi mastery KC viết (src/chat/roleplay.py).
Kết thúc phiên: Qwen chấm các việc của mục tiêu giao tiếp, cập nhật mức Giao tiếp theo cấp (src/chat/talk_goals.py)."""
import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from server.locks import user_lock
from server.deps import get_bot, get_con, get_kb_index_all, get_serve, get_settings, get_user
from server.schemas import RoleplayStartIn, RoleplayTurnIn
from src.bank.m2 import build_connective_rule, build_errant_map
from src.chat import roleplay as rp
from src.chat import talk_goals
from src.chat.grounding import ground_question
from src.config import load_kcs
from src.diagnosis.kc import Diagnoser
from src.diagnosis.service import _annotator
from src.ui_labels import mastery_level

router = APIRouter(prefix="/api/roleplay")
NOT_FOUND = "Không tìm thấy phiên hội thoại này."
NO_SERVE = ("Thực hành hội thoại cần máy phục vụ (Qwen) để đóng vai và tìm lỗi; hiện chưa kết nối. Bật notebook "
            "model_serve và đặt TLCN_SERVE_URL.")


def error_finder(serve):
    """Tìm lỗi một lượt: Qwen + LoRA sửa từng câu, ERRANT tách chỉnh sửa, gán KC (giống chẩn đoán bài viết)."""
    kcs = load_kcs()
    d = Diagnoser(serve.corrector, _annotator(), build_errant_map(kcs), build_connective_rule(kcs))
    return lambda text: d.diagnose(text)["edits"]


def _side_answerer(con, index_all, bot, settings):
    def answer(question: str, situation: dict) -> tuple[str, str]:
        g = ground_question(con, index_all, question, settings)
        ask = rp.SIDE_ASK.format(title=situation["title_vi"], role=situation["bot_role"], cefr=situation["cefr"])
        out = bot.answer(f"Tình huống: {situation['title_vi']} — {situation['setting']}", ask + question, None,
                         None, g.context)
        if not out:
            raise rp.RoleplayError("Máy phục vụ không trả lời câu hỏi phụ; hãy gửi lại.")
        return out.strip()[: int(settings["roleplay"]["max_reply_chars"])], "llm"
    return answer


def _situations(settings: dict) -> dict:
    return rp.load_situations(settings)


def _kc_names() -> dict:
    return {k["code"]: k.get("label_vi") or k["name"] for k in load_kcs()}


def _turn_view(t: dict, names: dict) -> dict:
    return {"id": t["id"], "role": t["role"], "text": t["text"], "side": bool(t["side"]), "source": t["source"],
            "errors": [{"kc": e["kc"], "kc_name": names.get(e["kc"], e["kc"]), "orig": e["orig"],
                        "correction": e["correction"], "sentence": e["sentence"], "sentence_fixed": e["sentence_fixed"]}
                       for e in t["errors"]]}


def _session_view(s: dict, situations: dict) -> dict:
    names, sit = _kc_names(), situations.get(s["situation"], {})
    return {"id": s["id"], "status": s["status"], "situation": _situation_view(sit) if sit else None,
            "turns": [_turn_view(t, names) for t in s["turns"]], "summary": s["summary"]}


def _situation_view(s: dict) -> dict:
    return {**{k: s[k] for k in ("id", "cefr", "title_vi", "learner_goal_vi", "bot_role", "role_vi", "vocab")},
            "goals": [{"id": g["id"], "vi": g["vi"], "phrases": g["phrases"]} for g in s["goals"]]}


def _mastery_view(con, user: str, settings: dict) -> list[dict]:
    """practiced = False: cấp chưa có phiên nào được chấm, p chỉ là giá trị khởi đầu của BKT (giao diện ghi "chưa luyện")."""
    seen = {r[0] for r in con.execute("SELECT level FROM talk_mastery WHERE user_id = ?", (user,))}
    return [{"level": lv, "p": p, "label": mastery_level(p, settings["ui"])["label"], "practiced": lv in seen}
            for lv, p in talk_goals.talk_mastery(con, user, settings).items()]


def talk_progress(con: sqlite3.Connection, user: str, settings: dict) -> dict:
    """Cho trang Tiến bộ: số phiên đã kết thúc, số việc đạt / đã chấm, mức Giao tiếp theo cấp."""
    done = con.execute("SELECT COUNT(*) FROM roleplay_session WHERE user_id = ? AND status = 'done'",
                       (user,)).fetchone()[0]
    n, k = con.execute("SELECT COUNT(*), COALESCE(SUM(achieved), 0) FROM talk_goal_result WHERE user_id = ?",
                       (user,)).fetchone()
    return {"sessions": done, "goals_total": n, "goals_done": k, "levels": _mastery_view(con, user, settings)}


def _get(con, user, sid) -> dict:
    s = rp.get(con, user, sid)
    if s is None:
        raise HTTPException(404, NOT_FOUND)
    return s


@router.get("/situations")
def situations(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
               settings: dict = Depends(get_settings), serve=Depends(get_serve)):
    sits = _situations(settings)
    return {"available": serve is not None, "message": None if serve else NO_SERVE,
            "situations": [_situation_view(s) for s in sits.values()], "mastery": _mastery_view(con, user, settings),
            "sessions": [{**r, "title_vi": sits.get(r["situation"], {}).get("title_vi")}
                         for r in rp.list_sessions(con, user)]}


@router.post("/sessions", status_code=201)
def create(body: RoleplayStartIn, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
           settings: dict = Depends(get_settings), serve=Depends(get_serve)):
    if serve is None:
        raise HTTPException(503, NO_SERVE)
    sits = _situations(settings)
    try:
        sid = rp.start(con, user, body.situation, settings, sits)
    except rp.RoleplayError as e:
        raise HTTPException(404, str(e))
    return {"session": _session_view(_get(con, user, sid), sits)}


@router.get("/sessions/{sid}")
def get_one(sid: str, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
            settings: dict = Depends(get_settings)):
    return {"session": _session_view(_get(con, user, sid), _situations(settings))}


@router.post("/sessions/{sid}/turns")
def turn(sid: str, body: RoleplayTurnIn, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
         settings: dict = Depends(get_settings), serve=Depends(get_serve), bot=Depends(get_bot),
         index_all=Depends(get_kb_index_all)):
    _get(con, user, sid)
    if serve is None:
        raise HTTPException(503, NO_SERVE)
    sits = _situations(settings)
    try:
        new = rp.take_turn(con, user, sid, body.text, find_errors=error_finder(serve), llm=serve.chat,
                           side_answer=_side_answerer(con, index_all, bot, settings), settings=settings,
                           situations=sits)
    except rp.RoleplayError as e:
        raise HTTPException(409 if "kết thúc" in str(e) or "tối đa" in str(e) else 422, str(e))
    names = _kc_names()
    return {"turns": [_turn_view(t, names) for t in new]}


@router.post("/sessions/{sid}/end")
def end(sid: str, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
        settings: dict = Depends(get_settings), serve=Depends(get_serve)):
    with user_lock(user):                         # hai yêu cầu kết thúc chồng nhau (hai tab, bấm lại) chạy lần lượt
        s = _get(con, user, sid)
        if s["status"] == "done":
            return {"summary": s["summary"]}
        if serve is None and talk_goals.learner_lines(s["turns"]):
            raise HTTPException(503, NO_SERVE)
        judge = None if serve is None else (
            lambda situation, turns: talk_goals.judge(serve.chat, situation, turns, settings))
        try:
            summary = rp.end(con, user, sid, _situations(settings), settings=settings, judge=judge)
        except rp.RoleplayError as e:
            raise HTTPException(503, str(e))
    return {"summary": summary}
