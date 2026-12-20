"""Thực hành hội thoại đóng vai (P3 phần B): người học chọn một tình huống (data/curated/practice_situations.yaml),
chatbot đóng vai bằng tiếng Anh ở trình độ của tình huống.

    sid = start(con, user, "cafe_order", settings, situations)
    turns = take_turn(con, user, sid, text, find_errors=..., llm=..., side_answer=..., settings=..., situations=...)
    summary = end(con, user, sid, situations, judge=lambda situation, turns: ..., settings=settings)

Mỗi lượt người học: tìm lỗi (`find_errors`, ở ứng dụng là Qwen + ERRANT như bài viết) → ghi sổ lỗi (error_log,
source 'conversation') → chatbot trả lời trong vai. Lỗi KHÔNG được nhắc trong lời đóng vai; giao diện hiện nhẹ bên
dưới lượt đó. Lượt viết bằng tiếng Việt là câu hỏi phụ: trả lời ngắn bằng tiếng Việt (`side_answer`), không tìm lỗi,
rồi nhắc quay lại vai. Lỗi không cập nhật mastery các KC viết (roleplay.mastery_weight = 0, người dùng chốt
2026-12-19). Kết thúc phiên: Qwen chấm các việc của mục tiêu giao tiếp (src/chat/talk_goals.py), cập nhật mức Giao
tiếp riêng theo cấp (người dùng chốt 2026-12-20).
Không có máy phục vụ thì không có chế độ này (server từ chối).
"""
import json
import re
import sqlite3
import uuid
from pathlib import Path
from typing import Callable

import yaml

from src import clock
from src.chat import talk_goals
from src.config import ROOT, load_kcs
from src.personal.errors import log_error
from src.personal.sentences import apply_in_sentence, sentence_edits

VI_LETTERS = set("àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ")
REQUIRED_FIELDS = ("cefr", "title_vi", "bot_role", "role_vi", "setting", "learner_goal_vi", "opening", "vocab",
                   "goals")
RETURN_LINE = "↩ Quay lại hội thoại: bạn trả lời tiếp câu của {role} ở trên nhé."
SYSTEM = (
    "You are role-playing a conversation with a Vietnamese learner of English.\n"
    "Your role: {bot_role}.\nSetting: {setting}\nLevel: {cefr}. {level_guide}\n"
    "Rules:\n"
    "- Stay in character at all times and speak only English.\n"
    "- Never correct the learner's grammar, spelling or word choice, never explain English, and never mention "
    "mistakes. Respond naturally to what the learner means.\n"
    "- Keep each reply short and end it with a question or a prompt that keeps the conversation going. Vary it; "
    "do not end every reply with the same question.\n"
    "- When the learner asks you something, answer it in character; do not ask the same question back.\n"
    "- Write only your own line: no role name in front, no lines for the learner, no narration. Never answer for "
    "the learner (no \"Yes, please\" or choices that the learner should make).\n"
    "- If you cannot understand the learner, politely ask them to say it again in another way.")
SIDE_ASK = ("Người học đang luyện hội thoại đóng vai ({title}; vai của trợ lý: {role}) thì hỏi phụ bằng tiếng Việt. "
            "Trả lời ngắn gọn bằng tiếng Việt (tối đa 60 từ). Nếu người học hỏi cách nói, đưa 1–2 câu tiếng Anh mẫu hợp "
            "tình huống và trình độ {cefr}. Không nhận xét lỗi của các lượt trước.\nCâu hỏi: ")


class RoleplayError(ValueError):
    """Lỗi người học thấy được (tình huống không có, phiên đã kết thúc, máy phục vụ không trả lời...)."""


def load_situations(settings: dict, path: Path | None = None) -> dict[str, dict]:
    p = Path(path) if path else ROOT / settings["roleplay"]["situations_file"]
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    out = {s["id"]: s for s in data.get("situations") or []}
    if len(out) != len(data.get("situations") or []):
        raise ValueError(f"{p}: trùng id tình huống")
    for sid, s in out.items():
        missing = [k for k in REQUIRED_FIELDS if not s.get(k)]
        if missing:
            raise ValueError(f"{p}: tình huống {sid} thiếu {', '.join(missing)}")
        talk_goals.check_goals(sid, s["goals"])
    return out


def check_mastery_weight(settings: dict) -> None:
    """Người dùng chốt không cập nhật mastery từ hội thoại; trọng số khác 0 chưa được thiết kế nên từ chối rõ ràng."""
    w = float(settings["roleplay"].get("mastery_weight", 0))
    if w != 0:
        raise ValueError(f"roleplay.mastery_weight = {w}: chỉ hỗ trợ 0 (lỗi hội thoại không cập nhật mastery)")


def is_side_question(text: str, min_vi_chars: int) -> bool:
    return sum(ch in VI_LETTERS for ch in (text or "").lower()) >= min_vi_chars


def clean_reply(text: str, max_chars: int) -> str:
    """Bỏ tên vai ở đầu ("Waiter: ..."), cắt ở chỗ mô hình viết thay người học ("Learner: ..."), gộp khoảng trắng."""
    t = (text or "").strip()
    t = re.split(r"\n\s*(?:learner|user|customer|student|you)\s*:", t, maxsplit=1, flags=re.I)[0]
    t = re.sub(r"^\s*[A-Z][\w .'-]{0,30}:\s+", "", t)
    t = " ".join(t.split()).strip('"“” ')
    if len(t) > max_chars:
        cut = t[:max_chars]
        end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
        t = cut[: end + 1] if end > 0 else cut.rstrip()
    return t


_WORD = re.compile(r"[a-z']+")
_SENT = re.compile(r"(?<=[.!?])\s+")
_FILLER = {"it", "that", "this", "the", "a", "an"}      # "about it" / "about that" vẫn là cùng một câu hỏi


def _words(sentence: str) -> set[str]:
    return set(_WORD.findall(sentence.lower())) - _FILLER


def drop_echo(reply: str, learner: str, threshold: float) -> str:
    """Bỏ câu hỏi trong lời đóng vai gần như trùng câu hỏi người học vừa gửi ("What do you think about it?" →
    "... What do you think about that?"). Độ giống = Jaccard trên tập từ (bỏ it/that/the/a); không bỏ nếu thành rỗng."""
    asked = [_words(q) for q in _SENT.split(learner or "") if q.strip().endswith("?")]
    if not asked:
        return reply
    keep = []
    for sent in _SENT.split(reply):
        w = _words(sent)
        echo = sent.strip().endswith("?") and w and any(len(w & a) / len(w | a) >= threshold for a in asked if a)
        if not echo:
            keep.append(sent)
    return " ".join(keep) if keep else reply


_BARE_ANSWER = re.compile(r"^(yes|no)(,?\s*(please|thanks|thank you))?\s*[.!]?$", re.I)


def drop_self_answer(reply: str) -> str:
    """Bỏ câu trả lời suông ngay sau câu hỏi của chính vai ("…cake? Yes, please. Is that right?"): mô hình nói thay
    người học. Câu trả lời có nội dung ("Yes, about ten minutes") giữ nguyên."""
    sents = _SENT.split(reply)
    keep = [s for i, s in enumerate(sents)
            if not (i > 0 and sents[i - 1].strip().endswith("?") and _BARE_ANSWER.match(s.strip()))]
    return " ".join(keep) if keep else reply


def role_messages(situation: dict, turns: list[dict], settings: dict) -> list[dict]:
    """Prompt đóng vai: hướng dẫn vai + câu mở đầu + các cặp lượt gần nhất (bỏ câu hỏi phụ và lời trả lời phụ)."""
    cfg = settings["roleplay"]
    system = SYSTEM.format(bot_role=situation["bot_role"], setting=situation["setting"], cefr=situation["cefr"],
                           level_guide=cfg["level_guides"].get(situation["cefr"], ""))
    convo = [{"role": "assistant" if t["role"] == "bot" else "user", "content": t["text"]}
             for t in turns if t["role"] in ("bot", "user") and not t.get("side")]
    keep = 2 * int(cfg["history_turns"]) + 1
    if len(convo) > keep:
        convo = convo[:1] + convo[-(keep - 1):]          # luôn giữ câu mở đầu (vai, bối cảnh)
    return [{"role": "system", "content": system}, *convo]


def _turn(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["errors"] = json.loads(d["errors"]) if d.get("errors") else []
    return d


def get(con: sqlite3.Connection, user: str, sid: str) -> dict | None:
    row = con.execute("SELECT * FROM roleplay_session WHERE id = ? AND user_id = ?", (sid, user)).fetchone()
    if row is None:
        return None
    s = dict(row)
    s["summary"] = json.loads(s["summary"]) if s["summary"] else None
    s["turns"] = [_turn(r) for r in con.execute("SELECT * FROM roleplay_turn WHERE session_id = ? ORDER BY id", (sid,))]
    return s


def list_sessions(con: sqlite3.Connection, user: str, limit: int = 20) -> list[dict]:
    return [dict(r) for r in con.execute(
        "SELECT id, situation, status, created_at, ended_at FROM roleplay_session WHERE user_id = ? "
        "ORDER BY created_at DESC, rowid DESC LIMIT ?", (user, limit))]


def _add_turn(con, sid: str, role: str, text: str, *, side: bool = False, errors: list | None = None,
              source: str | None = None) -> int:
    return con.execute("INSERT INTO roleplay_turn(session_id, role, text, side, errors, source, created_at) "
                       "VALUES (?,?,?,?,?,?,?)",
                       (sid, role, text, int(side), json.dumps(errors, ensure_ascii=False) if errors else None,
                        source, clock.now())).lastrowid


def start(con: sqlite3.Connection, user: str, situation_id: str, settings: dict, situations: dict) -> str:
    check_mastery_weight(settings)
    s = situations.get(situation_id)
    if s is None:
        raise RoleplayError("Không có tình huống này.")
    sid = uuid.uuid4().hex
    with con:
        con.execute("INSERT INTO roleplay_session(id, user_id, situation, status, created_at) VALUES (?,?,?,?,?)",
                    (sid, user, situation_id, "active", clock.now()))
        _add_turn(con, sid, "bot", s["opening"], source="template")
    return sid


def _error_entries(text: str, edits: list[dict]) -> list[dict]:
    """Chỉnh sửa có KC, kèm câu chứa lỗi và câu đó chỉ sửa đúng chỉnh sửa này (như sổ lỗi của bài viết)."""
    out = []
    for i, e in enumerate(edits):
        if not e.get("kc"):
            continue
        found = sentence_edits(text, edits, i)
        if found:
            raw, local, li = found
            original, fixed = " ".join(raw.split()), apply_in_sentence(raw, local, {li})
        elif e.get("char_start") is not None:          # không khớp câu nào: áp chỉnh sửa trên cả lượt
            original, fixed = text, apply_in_sentence(text, [e], {0})
        else:
            continue
        out.append({"kc": e["kc"], "type": e.get("type"), "orig": e.get("orig", ""),
                    "correction": e.get("correction", ""), "char_start": e.get("char_start"),
                    "char_end": e.get("char_end"), "sentence": original, "sentence_fixed": fixed})
    return out


def take_turn(con: sqlite3.Connection, user: str, sid: str, text: str, *, find_errors: Callable[[str], list[dict]],
              llm: Callable, side_answer: Callable[[str, dict], tuple[str, str]] | None, settings: dict,
              situations: dict) -> list[dict]:
    """Một lượt người học. Gọi mô hình trước, chỉ ghi DB khi mọi bước thành công (lỗi máy phục vụ: không lưu gì,
    người học gửi lại). Trả các lượt mới (lượt người học + câu trả lời)."""
    check_mastery_weight(settings)
    cfg = settings["roleplay"]
    s = get(con, user, sid)
    if s is None:
        raise RoleplayError("Không tìm thấy phiên hội thoại này.")
    if s["status"] != "active":
        raise RoleplayError("Phiên hội thoại đã kết thúc; hãy bắt đầu phiên mới.")
    text = " ".join((text or "").split())
    if not text or len(text) > int(cfg["max_turn_chars"]):
        raise RoleplayError(f"Mỗi lượt cần từ 1 đến {cfg['max_turn_chars']} ký tự.")
    if sum(t["role"] == "user" for t in s["turns"]) >= int(cfg["max_turns"]):
        raise RoleplayError("Phiên đã đủ số lượt tối đa; hãy kết thúc để xem tóm tắt.")
    situation = situations[s["situation"]]

    if is_side_question(text, int(cfg["side_min_vi_chars"])):
        if side_answer is None:
            raise RoleplayError("Câu hỏi phụ cần máy phục vụ.")
        answer, source = side_answer(text, situation)
        reply = f"{answer.strip()}\n\n{RETURN_LINE.format(role=situation['role_vi'])}"
        with con:
            u = _add_turn(con, sid, "user", text, side=True)
            a = _add_turn(con, sid, "side", reply, source=source)
        return [_turn(r) for r in con.execute("SELECT * FROM roleplay_turn WHERE id IN (?, ?) ORDER BY id", (u, a))]

    try:
        edits = find_errors(text)
        msgs = role_messages(situation, [*s["turns"], {"role": "user", "text": text, "side": 0}], settings)
        raw = llm(msgs, max_new_tokens=int(cfg["max_new_tokens"]))
    except (RuntimeError, ValueError, OSError) as e:
        raise RoleplayError(f"Máy phục vụ không trả lời ({e}); hãy gửi lại.") from e
    reply = drop_self_answer(drop_echo(clean_reply(raw, int(cfg["max_reply_chars"])), text,
                                       float(cfg["echo_similarity"])))
    if not reply:
        raise RoleplayError("Mô hình không trả lời được lượt này; hãy gửi lại.")
    errors = _error_entries(text, edits)
    with con:
        u = _add_turn(con, sid, "user", text, errors=errors)
        for i, e in enumerate(errors):
            log_error(con, user, e["kc"], e["type"], e["sentence"], e["sentence_fixed"], "conversation",
                      f"{sid}:{u}:{i}")
        a = _add_turn(con, sid, "bot", reply, source="llm")
    return [_turn(r) for r in con.execute("SELECT * FROM roleplay_turn WHERE id IN (?, ?) ORDER BY id", (u, a))]


def summarize(con: sqlite3.Connection, s: dict, situations: dict) -> dict:
    """Tóm tắt phiên: số lượt, lỗi theo KC (tối đa 3 ví dụ mỗi KC), từ gợi ý của tình huống (đã dùng chưa, nghĩa
    tiếng Việt nếu đã kiểm tay)."""
    kcs = {k["code"]: k for k in load_kcs()}
    learner = [t for t in s["turns"] if t["role"] == "user" and not t["side"]]
    by: dict[str, list] = {}
    for t in learner:
        for e in t["errors"]:
            by.setdefault(e["kc"], []).append({"original": e["sentence"], "correction": e["sentence_fixed"]})
    errors = [{"kc": kc, "name": kcs[kc].get("label_vi") or kcs[kc]["name"], "count": len(v), "examples": v[:3]}
              for kc, v in sorted(by.items(), key=lambda kv: int(kv[0][1:])) if kc in kcs]
    said = " ".join(t["text"].lower() for t in learner)
    vocab = []
    for w in situations[s["situation"]]["vocab"]:
        row = con.execute("SELECT meaning_vi FROM vocab WHERE word = ? AND meaning_vi_reviewed = 1", (w,)).fetchone()
        vocab.append({"word": w, "meaning": row["meaning_vi"] if row else None,
                      "used": re.search(rf"(?<![a-z]){re.escape(w)}", said) is not None})
    return {"turns": len(learner), "total_errors": sum(e["count"] for e in errors), "errors": errors, "vocab": vocab}


def end(con: sqlite3.Connection, user: str, sid: str, situations: dict, *,
        judge: Callable[[dict, list[dict]], list[dict]] | None = None, settings: dict | None = None) -> dict:
    """Kết thúc phiên và lưu tóm tắt. Có `judge` (và settings) và có ít nhất một lượt tiếng Anh: chấm các việc của
    mục tiêu, cập nhật mức Giao tiếp của cấp — cùng một giao dịch với việc đóng phiên. Chấm lỗi: phiên vẫn mở
    (RoleplayError), người học bấm kết thúc lại. Phiên đã kết thúc: trả tóm tắt cũ, không chấm lại."""
    if judge is not None and settings is None:
        raise ValueError("end(judge=...) cần settings")
    s = get(con, user, sid)
    if s is None:
        raise RoleplayError("Không tìm thấy phiên hội thoại này.")
    if s["status"] == "done":
        return s["summary"]
    summary = summarize(con, s, situations)
    situation = situations[s["situation"]]
    results = None
    if judge is not None and talk_goals.learner_lines(s["turns"]):
        try:
            results = judge(situation, s["turns"])
        except talk_goals.JudgeError as e:
            raise RoleplayError(f"{e}; hãy bấm kết thúc lại.") from e
    summary["goals"], summary["talk_mastery"] = results, None
    with con:
        # chỉ yêu cầu đóng được phiên (còn 'active') mới ghi: hai yêu cầu kết thúc chồng nhau không ghi hai lần
        closed = con.execute("UPDATE roleplay_session SET status = 'done', ended_at = ? WHERE id = ? AND "
                             "status = 'active'", (clock.now(), sid)).rowcount
        if closed:
            if results is not None:
                summary["talk_mastery"] = talk_goals.record(con, user, sid, situation["cefr"], results, settings)
            con.execute("UPDATE roleplay_session SET summary = ? WHERE id = ?",
                        (json.dumps(summary, ensure_ascii=False), sid))
    return summary if closed else get(con, user, sid)["summary"]
