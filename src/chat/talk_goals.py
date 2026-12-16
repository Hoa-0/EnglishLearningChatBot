"""Mục tiêu giao tiếp (P6 phần 4): mỗi tình huống đóng vai có 2–4 việc nhỏ (`goals`); khi kết thúc phiên, Qwen chấm
từng việc đạt hay chưa. Bằng chứng là SỐ lượt của người học (L1, L2…), không phải câu trích: một việc chỉ tính đạt khi
trỏ đúng một lượt có thật, và lượt đó hiện cho người học xem.

Lượt bằng chứng chỉ là lời đáp suông ("OK, thank you.", "No problem.") không tính (người dùng chọn 2026-12-20, sau
đánh giá v1: 3/4 ca chấm đạt sai lấy bằng chứng kiểu này).

Mức thành thạo Giao tiếp tính riêng theo cấp của tình huống (A2/B1/B2), BKT với MỖI PHIÊN là một lần: đúng khi đạt đủ
mọi việc; xác suất đoán đúng `roleplay.session_guess` (Qwen chấm rộng tay). Không đụng mastery các KC viết (lỗi hội
thoại vẫn chỉ vào sổ lỗi).
"""
import json
import re
import sqlite3

from src import clock
from src.bkt.model import bkt_update

LEVELS = ["A2", "B1", "B2"]
ACK_WORDS = {"yes", "yeah", "yep", "no", "nope", "ok", "okay", "sure", "thanks", "thank", "you", "very", "much", "so",
             "problem", "maybe", "hmm", "um", "uh", "fine", "alright", "right", "please", "great", "good", "cool",
             "of", "course", "i", "see", "oh", "ah", "nice", "perfect", "that's", "thats"}
SYSTEM = ("You check whether an English learner completed tasks in a role-play conversation. Only the learner's lines "
          "(L1, L2, ...) count. A task is done when a learner line clearly does it, even with grammar mistakes. A task "
          "is not done if only the other speaker did it or if the learner only said yes or no to the other speaker.")
ASK = ("Situation: {setting}\nThe other speaker (Partner): {bot_role}\n\nConversation:\n{transcript}\n\nTasks:\n{tasks}"
       "\n\nFor every task give one JSON object: {{\"task\": <task number>, \"done\": true or false, \"line\": <number "
       "of the learner line that does it, or null>}}. Reply with one JSON list only, for example "
       "[{{\"task\": 1, \"done\": true, \"line\": 2}}, {{\"task\": 2, \"done\": false, \"line\": null}}].")
RETRY = "Your reply could not be used ({why}). Reply again with the JSON list only, one object for each of the {n} tasks."


class JudgeError(ValueError):
    """Không chấm được (máy phục vụ lỗi hoặc trả lời không đọc được sau khi thử lại)."""


def check_goals(sid: str, goals) -> None:
    if not isinstance(goals, list) or not 2 <= len(goals) <= 4:
        raise ValueError(f"tình huống {sid}: cần 2–4 việc (goals)")
    ids = [g.get("id") for g in goals if isinstance(g, dict)]
    if len(ids) != len(goals) or len(set(ids)) != len(ids) or not all(ids):
        raise ValueError(f"tình huống {sid}: mỗi việc cần id riêng")
    for g in goals:
        if not g.get("vi") or not g.get("en"):
            raise ValueError(f"tình huống {sid}, việc {g['id']}: thiếu vi hoặc en")
        ph = g.get("phrases")
        if not isinstance(ph, list) or not 2 <= len(ph) <= 3 or not all(isinstance(x, str) and x for x in ph):
            raise ValueError(f"tình huống {sid}, việc {g['id']}: cần 2–3 cụm từ gợi ý")


def learner_lines(turns: list[dict]) -> list[str]:
    return [t["text"] for t in turns if t["role"] == "user" and not t.get("side")]


def judge_messages(situation: dict, turns: list[dict]) -> tuple[list[dict], list[str]]:
    out, lines = [], []
    for t in turns:
        if t.get("side") or t["role"] == "side":
            continue
        if t["role"] == "user":
            lines.append(t["text"])
            out.append(f"L{len(lines)}: {t['text']}")
        else:
            out.append(f"Partner: {t['text']}")
    tasks = "\n".join(f"{i}. {g['en']}" for i, g in enumerate(situation["goals"], start=1))
    ask = ASK.format(setting=situation["setting"], bot_role=situation["bot_role"], transcript="\n".join(out),
                     tasks=tasks)
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": ask}], lines


def is_bare_ack(text: str) -> bool:
    """Lượt chỉ gồm lời đáp suông (có/không/cảm ơn/được) — không đủ làm bằng chứng cho một việc. Chữ số là nội dung
    ("2, please.", "9 am")."""
    words = re.findall(r"[a-z0-9']+", (text or "").lower().replace("’", "'"))
    return all(w in ACK_WORDS for w in words)


def _line(v) -> int | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, str) and re.fullmatch(r"\s*L?\s*\d+\s*", v, re.I):
        return int(re.sub(r"\D", "", v))
    return None


def parse_judgement(reply: str, n_goals: int, n_lines: int) -> list[dict] | None:
    """Danh sách theo thứ tự việc: {achieved, line}; None nếu không đọc được hoặc thiếu việc. "done" mà không trỏ
    được lượt người học có thật thì tính chưa đạt."""
    a, b = (reply or "").find("["), (reply or "").rfind("]")
    if a < 0 or b <= a:
        return None
    try:
        items = json.loads(reply[a:b + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(items, list):
        return None
    got: dict[int, dict] = {}
    for it in items:
        if not isinstance(it, dict) or not isinstance(it.get("done"), bool):
            return None
        k = _line(it.get("task"))
        if k is None or not 1 <= k <= n_goals:
            return None
        ln = _line(it.get("line"))
        ok = it["done"] and ln is not None and 1 <= ln <= n_lines
        got[k] = {"achieved": ok, "line": ln if ok else None}
    if len(got) != n_goals:
        return None
    return [got[k] for k in range(1, n_goals + 1)]


def judge(llm, situation: dict, turns: list[dict], settings: dict) -> list[dict]:
    """Chấm các việc của tình huống; thử lại một lần (gửi kèm lý do). Trả [{id, vi, achieved, line, evidence}]."""
    msgs, lines = judge_messages(situation, turns)
    goals = situation["goals"]
    tokens = int(settings["roleplay"]["goal_max_new_tokens"])
    parsed, raw = None, ""
    for attempt in range(2):
        try:
            raw = llm(msgs, max_new_tokens=tokens)
        except (RuntimeError, ValueError, OSError) as e:
            raise JudgeError(f"Máy phục vụ không trả lời ({str(e).split(' tại ')[0]})") from e
        parsed = parse_judgement(raw, len(goals), len(lines))
        if parsed is not None:
            break
        if attempt == 0:
            msgs = [*msgs, {"role": "assistant", "content": raw or ""},
                    {"role": "user", "content": RETRY.format(why="not a complete JSON list", n=len(goals))}]
    if parsed is None:
        raise JudgeError("Mô hình không chấm được mục tiêu")
    out = []
    for g, r in zip(goals, parsed):
        ok = r["achieved"] and not is_bare_ack(lines[r["line"] - 1])
        out.append({"id": g["id"], "vi": g["vi"], "achieved": ok, "line": r["line"] if ok else None,
                    "evidence": lines[r["line"] - 1] if ok else None})
    return out


def talk_mastery(con: sqlite3.Connection, user_id: str, settings: dict) -> dict[str, float]:
    init = float(settings["roleplay"]["init_mastery"])
    have = dict(con.execute("SELECT level, p FROM talk_mastery WHERE user_id = ?", (user_id,)).fetchall())
    return {lv: have.get(lv, init) for lv in LEVELS}


def record(con: sqlite3.Connection, user_id: str, sid: str, level: str, results: list[dict], settings: dict) -> dict:
    """Ghi kết quả từng việc và cập nhật mức Giao tiếp của cấp (một bước BKT cho cả phiên: đúng khi đạt mọi việc);
    gọi bên trong giao dịch của người gọi."""
    before = talk_mastery(con, user_id, settings)[level]
    params = {**settings["bkt"], "guess": {"talk": float(settings["roleplay"]["session_guess"])}}
    p = bkt_update(before, all(r["achieved"] for r in results), "talk", params)
    now = clock.now()
    for r in results:
        con.execute("INSERT INTO talk_goal_result(session_id, user_id, level, goal_id, achieved, line, mastery_before, "
                    "mastery_after, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                    (sid, user_id, level, r["id"], int(r["achieved"]), r["line"], before, p, now))
    con.execute("INSERT INTO talk_mastery(user_id, level, p, updated_at) VALUES (?,?,?,?) ON CONFLICT(user_id, level) "
                "DO UPDATE SET p = excluded.p, updated_at = excluded.updated_at", (user_id, level, p, now))
    return {"level": level, "before": before, "after": p}
