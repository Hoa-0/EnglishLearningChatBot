"""Sinh câu hỏi đọc hiểu bằng Qwen (POST /chat của máy phục vụ) và lọc bằng kiểm tra tự trả lời.

Mỗi bài 3 lượt gọi: (1) sinh câu hỏi dạng JSON; (2) trả lời cả bộ khi CÓ bài đọc; (3) trả lời cả bộ khi KHÔNG có bài
(được trả "X" = không biết). Câu đạt khi cấu trúc hợp lệ, (2) đúng đáp án và (3) khác đáp án.
Kết quả mỗi bài là một dòng JSONL, ghi ngay khi xong, nên chạy lại thì tiếp từ bài chưa có.
Lỗi máy phục vụ: còn sống (/health) thì thử lại rồi ghi bài đó status "error"; không còn sống `max_failures` lần
liên tiếp thì dừng gọn (không ghi bài dở).
"""
import json
import random
import re
import time
from pathlib import Path

from src import clock
from src.reading.text import trim_passage

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)
_ANS = re.compile(r"(\d+)\s*[:.)\-]\s*([A-DX])(?![A-Za-z])")
_QUOTES = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'"})
KIND_HELP = {
    "main": "the main idea of the whole passage",
    "detail": "a specific fact stated in the passage",
    "vocab": "the meaning of a word or phrase as it is used in the passage",
    "inference": "something not stated directly but clearly implied by the passage",
}


def _norm(s: str) -> str:
    return " ".join(str(s).translate(_QUOTES).split()).casefold()


def _loose(s: str) -> str:
    """So câu trích: bỏ dấu câu và khoảng trắng thừa (mô hình hay chép lệch khoảng trắng quanh dấu nháy)."""
    return " ".join(re.sub(r"[^\w\s]", " ", str(s).translate(_QUOTES)).split()).casefold()


def gen_messages(title: str, text: str, cefr: str, kinds: dict) -> list[dict]:
    spec = "; ".join(f"{n} × {k} ({KIND_HELP[k]})" for k, n in kinds.items())
    total = sum(kinds.values())
    prompt = (
        f"Write {total} multiple-choice reading comprehension questions for English learners at CEFR level {cefr}.\n"
        f"Question types: {spec}.\n"
        "Rules: use simple English at the learner's level; each question has exactly 4 different options and exactly "
        "one correct answer that the passage supports; wrong options must be clearly wrong according to the passage; "
        "put the correct answer in different positions (A, B, C or D) across the questions; "
        "do not ask about the title.\n"
        "For every question give `evidence`: one sentence copied word for word from the passage that supports the "
        "answer (for the main-idea question evidence may be an empty string).\n"
        'Reply with ONLY a JSON array, no other text: [{"kind": "main|detail|vocab|inference", "question": "...", '
        '"options": ["...", "...", "...", "..."], "answer": 0, "evidence": "..."}] where answer is the index 0-3 '
        "of the correct option.\n\n"
        f"Title: {title}\n\nPassage:\n{text}")
    return [{"role": "system", "content": "You write careful reading comprehension tests."},
            {"role": "user", "content": prompt}]


def answer_messages(text: str | None, questions: list[dict]) -> list[dict]:
    qs = "\n".join(f"{i}. {x['question']}\n" + "\n".join(f"   {'ABCD'[j]}) {o}" for j, o in enumerate(x["options"]))
                   for i, x in enumerate(questions, start=1))
    if text is None:
        head = ("You do NOT have the passage these questions are about. Answer only if you are sure from general "
                "knowledge alone; otherwise answer X.\n")
    else:
        head = f"Passage:\n{text}\n\n"
    return [{"role": "user", "content": head + "Answer each question. Reply with one line only, like "
                                               "'1:B 2:D 3:A', using X when you cannot know.\n\n" + qs}]


def _extract(reply: str):
    m = _FENCE.search(reply)
    body = m.group(1) if m else reply
    i, j = body.find("["), body.rfind("]")
    if i < 0 or j <= i:
        raise ValueError("no JSON array found")
    return json.loads(body[i:j + 1])


def _parse(reply: str, text: str, kinds: dict, min_ev: int = 5) -> tuple[list[dict] | None, str]:
    try:
        data = _extract(reply)
    except (ValueError, json.JSONDecodeError) as e:
        return None, f"the reply is not a JSON array ({e})"
    if not isinstance(data, list) or not all(isinstance(x, dict) for x in data):
        return None, "the JSON must be an array of objects"
    out = []
    for x in data:
        kind, opts, ans = x.get("kind"), x.get("options"), x.get("answer")
        if isinstance(ans, str) and ans.strip().upper() in ("A", "B", "C", "D"):
            ans = "ABCD".index(ans.strip().upper())
        if kind not in kinds or not isinstance(x.get("question"), str) or not x["question"].strip() \
                or not isinstance(opts, list) or len(opts) != 4 or not all(isinstance(o, str) for o in opts) \
                or not isinstance(ans, int) or isinstance(ans, bool) or not 0 <= ans <= 3:
            return None, "each object needs kind, question, 4 string options and answer 0-3"
        ev = x.get("evidence")
        ev = ev if isinstance(ev, str) else ""
        distinct = len({_norm(o) for o in opts}) == 4
        ev_ok = kind == "main" or (len(_loose(ev).split()) >= min_ev and _loose(ev) in _loose(text))
        out.append({"kind": kind, "question": x["question"].strip(), "options": [o.strip() for o in opts],
                    "answer": ans, "evidence": ev.strip(), "valid": distinct and ev_ok})
    counts = {k: sum(1 for x in out if x["kind"] == k) for k in kinds}
    if counts != dict(kinds):
        return None, f"you must give exactly these numbers of questions per kind: {dict(kinds)}"
    return out, ""


def parse_questions(reply: str, text: str, kinds: dict) -> list[dict] | None:
    return _parse(reply, text, kinds)[0]


def parse_answers(reply: str, n: int) -> list[int | None]:
    """Dòng cuối cùng có dạng "1:B 2:X …" (mô hình đôi khi giải thích trước rồi mới trả lời)."""
    lines = [ln for ln in reply.splitlines() if _ANS.search(ln)]
    got: dict[int, int | None] = {}
    for num, letter in (_ANS.findall(lines[-1]) if lines else []):
        k = int(num)
        if 1 <= k <= n and k not in got:
            letter = letter.upper()
            got[k] = None if letter == "X" else "ABCD".index(letter)
    return [got.get(i) for i in range(1, n + 1)]


def _shuffle_q(q: dict, seed: str) -> dict:
    """Trộn phương án (tất định) trước khi kiểm: Qwen hay dồn đáp án ở B, lượt đoán không có bài cũng hay chọn B."""
    perm = list(range(len(q["options"])))
    random.Random(seed).shuffle(perm)
    return {**q, "options": [q["options"][i] for i in perm], "answer": perm.index(q["answer"])}


def process_passage(chat, reading: dict, cfg: dict) -> dict:
    text = trim_passage(reading["text"], int(cfg["max_words"]))
    kinds = dict(cfg["kinds"])
    msgs = gen_messages(reading["title"], text, reading["cefr"], kinds)
    reply = chat(msgs, max_new_tokens=int(cfg["gen_max_new_tokens"]))
    min_ev = int(cfg.get("evidence_min_words", 5))
    qs, why = _parse(reply, text, kinds, min_ev)
    if qs is None:                     # /chat giải mã tất định: gửi kèm lỗi để mô hình sửa, không hỏi y hệt
        msgs = msgs + [{"role": "assistant", "content": reply},
                       {"role": "user", "content": f"That reply was not valid: {why}. Reply again with ONLY the "
                                                   "JSON array."}]
        reply = chat(msgs, max_new_tokens=int(cfg["gen_max_new_tokens"]))
        qs, why = _parse(reply, text, kinds, min_ev)
    base = {"reading_id": reading["id"], "cefr": reading["cefr"], "title": reading["title"],
            "words_used": len(text.split()), "created_at": clock.now()}
    if qs is None:
        return {**base, "status": "invalid", "error": why[:200], "questions": []}
    qs = [_shuffle_q(x, f"{reading['id']}:{i}") for i, x in enumerate(qs)]
    n = len(qs)
    opened = parse_answers(chat(answer_messages(text, qs), max_new_tokens=int(cfg["answer_max_new_tokens"])), n)
    closed = parse_answers(chat(answer_messages(None, qs), max_new_tokens=int(cfg["answer_max_new_tokens"])), n)
    if n >= 3 and closed[0] is not None and len(set(closed)) == 1:
        closed = [None] * n            # đoán cùng một chữ cho mọi câu: không cho thông tin gì (coi như không biết)
    for x, o, c in zip(qs, opened, closed):
        x["open_answer"], x["closed_answer"] = o, c
        x["passed"] = bool(x["valid"] and o == x["answer"] and c != x["answer"])
    return {**base, "status": "ok", "questions": qs}


def _order(readings: list[dict]) -> list[dict]:
    by = {lv: sorted((r for r in readings if r["cefr"] == lv), key=lambda r: r["id"]) for lv in ("A2", "B1", "B2")}
    out = []
    for i in range(max((len(v) for v in by.values()), default=0)):
        out += [by[lv][i] for lv in ("A2", "B1", "B2") if i < len(by[lv])]
    return out


def read_rows(path: Path) -> dict[str, dict]:
    rows: dict[str, dict] = {}
    if not Path(path).exists():
        return rows
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue                    # dòng ghi dở khi máy tắt
        if isinstance(r, dict) and r.get("reading_id"):
            rows[r["reading_id"]] = r
    return rows


def _safe(msg: str) -> str:
    return msg.split(" tại ")[0][:200]          # bỏ địa chỉ máy phục vụ khỏi thông báo lỗi


def run(chat, readings: list[dict], out_path, cfg: dict, max_passages: int | None = None, retry_failed: bool = False,
        sleep=time.sleep, log=print, health=None) -> dict:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    have = read_rows(out_path)
    todo = [r for r in _order(readings) if r["id"] not in have
            or (retry_failed and have[r["id"]].get("status") in ("invalid", "error"))]
    done = passed = fails = err_rows = 0
    stopped = None

    def alive() -> bool:
        try:
            return bool(health and health())
        except Exception:                                   # noqa: BLE001 — máy phục vụ không trả lời
            return False

    try:
        with open(out_path, "a", encoding="utf-8") as f:
            for r in todo:
                if max_passages is not None and done >= max_passages:
                    stopped = "limit"
                    break
                tries = 0
                while True:
                    try:
                        row = process_passage(chat, r, cfg)
                        fails = 0
                        break
                    except KeyboardInterrupt:
                        raise
                    except Exception as e:                       # noqa: BLE001 — trả lời lạ: ghi bài lỗi, sang bài sau
                        if not isinstance(e, RuntimeError):
                            row = {"reading_id": r["id"], "cefr": r["cefr"], "title": r["title"], "status": "invalid",
                                   "error": f"{type(e).__name__}: {_safe(str(e))}", "questions": [],
                                   "created_at": clock.now()}
                            break
                        tries += 1
                        healthy = alive()
                        if healthy:
                            fails = 0
                        else:
                            fails += 1
                            if fails >= int(cfg["max_failures"]):
                                log(f"Máy phục vụ ngừng trả lời sau {done} bài; chạy lại để tiếp tục.")
                                return {"done": done, "passed": passed, "stopped": "server"}
                        if healthy and tries >= int(cfg["passage_tries"]):
                            row = {"reading_id": r["id"], "cefr": r["cefr"], "title": r["title"], "status": "error",
                                   "error": _safe(str(e)), "questions": [], "created_at": clock.now()}
                            break
                        log(f"  lỗi ({_safe(str(e))}); thử lại sau {cfg['retry_wait']} giây")
                        sleep(float(cfg["retry_wait"]))
                err_rows = err_rows + 1 if row["status"] == "error" else 0
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                f.flush()
                done += 1
                k = sum(1 for q in row.get("questions", []) if q.get("passed"))
                passed += k
                log(f"[{done}/{len(todo)}] {r['cefr']} {r['id']}: {row['status']}, {k} câu đạt")
                if err_rows >= int(cfg["max_failures"]):      # /health còn sống nhưng bài nào cũng lỗi: coi như đã dừng
                    log(f"{err_rows} bài liên tiếp lỗi; dừng. Chạy lại (--retry-failed) khi máy phục vụ ổn định.")
                    return {"done": done, "passed": passed, "stopped": "server"}
    except KeyboardInterrupt:
        stopped = "interrupt"
        log("Đã dừng theo yêu cầu; chạy lại để tiếp tục.")
    return {"done": done, "passed": passed, "stopped": stopped}
