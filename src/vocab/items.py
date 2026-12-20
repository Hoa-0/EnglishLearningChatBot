"""Sinh bài từ vựng lúc chạy (không lưu vào bảng exercise): chọn nghĩa (mcq4) và điền từ vào câu ví dụ (fill).

Nghĩa dùng làm đáp án được chấm: tiếng Việt chỉ khi đã kiểm tay (meaning_vi_reviewed hoặc nguồn manual),
ngược lại định nghĩa tiếng Anh NGSL. Bốn phương án cùng một ngôn ngữ với đáp án.
"""
import json
import random
import re
import sqlite3

from src.bank.grade import grade
from src.kb.search import MACHINE_LABEL, strip_accents
from src.kb.store import get_word
from src.vocab.examples import examples_for

BLANK = "___"
_EN_STOP = {"the", "and", "for", "with", "that", "which", "who", "something", "someone", "somebody", "thing",
            "things", "from", "into", "about", "very", "used", "being", "make", "have", "your", "their", "its",
            "you", "are", "was", "not", "one", "other", "etc", "way", "person", "people"}
_VI_STOP = {"va", "cua", "la", "mot", "cac", "nhung", "su", "viec", "cai", "cho", "de", "voi", "trong", "hoac"}


def _vi_ok(w: dict) -> bool:
    return bool(w.get("meaning_vi")) and (bool(w.get("meaning_vi_reviewed")) or w.get("meaning_vi_source") == "manual")


def graded_meaning(w: dict) -> dict:
    return {"text": w["meaning_vi"], "lang": "vi"} if _vi_ok(w) else {"text": w["definition_en"], "lang": "en"}


def card_meaning(w: dict) -> dict:
    machine = bool(w.get("meaning_vi")) and not _vi_ok(w)
    return {"vi": w.get("meaning_vi") or None, "vi_label": MACHINE_LABEL if machine else None,
            "en": w["definition_en"]}


def _content(text: str, lang: str) -> set[str]:
    if lang == "vi":
        return {t for t in re.findall(r"\w+", strip_accents(text).casefold()) if t not in _VI_STOP}
    return {t for t in re.findall(r"[a-z]+", text.casefold()) if len(t) > 2 and t not in _EN_STOP}


def _candidates(con: sqlite3.Connection, lang: str) -> list[dict]:
    col = "meaning_vi" if lang == "vi" else "definition_en"
    out = []
    for r in con.execute(f"SELECT word, cefr, pos, {col} FROM vocab WHERE {col} IS NOT NULL AND {col} != '' "
                         "ORDER BY rank IS NULL, rank, word"):
        out.append({"word": r[0], "cefr": r[1], "pos": set(json.loads(r[2] or "[]")), "text": r[3]})
    return out


def meaning_item(con: sqlite3.Connection, word: str, rng: random.Random, levels: list[str]) -> dict:
    w = get_word(con, word)
    m = graded_meaning(w)
    used = _content(m["text"], m["lang"])
    pos = set(w["pos"])
    pool = [c for c in _candidates(con, m["lang"]) if c["word"] != word]
    picked: list[str] = []
    for keep in (lambda c: c["cefr"] == w["cefr"] and c["pos"] & pos,
                 lambda c: c["cefr"] in levels and c["pos"] & pos,
                 lambda c: True):
        tier = [c for c in pool if keep(c) and c["text"] not in picked and c["text"] != m["text"]
                and not (_content(c["text"], m["lang"]) & used)]
        rng.shuffle(tier)
        for c in tier:
            if len(picked) == 3:
                break
            if c["text"] not in picked:
                picked.append(c["text"])
        if len(picked) == 3:
            break
    options = picked + [m["text"]]
    rng.shuffle(options)
    return {"kind": "meaning", "type": "mcq4", "word": word, "prompt": word, "pos": w["pos"], "options": options,
            "answer": m["text"], "lang": m["lang"]}


def leaks_word(text: str, forms: list[str]) -> bool:
    """Văn bản có chứa (nguyên từ, không phân biệt hoa thường) một dạng của từ không."""
    toks = set(re.findall(r"[a-z]+(?:'[a-z]+)?", (text or "").casefold()))
    return any(f.casefold() in toks for f in forms if f)


def fill_item(con: sqlite3.Connection, word: str, rng: random.Random) -> dict | None:
    exs = examples_for(con, word)
    if not exs:
        return None
    w = get_word(con, word)
    meaning = graded_meaning(w)
    if leaks_word(meaning["text"], [word, *(w.get("forms") or [])]):
        return None                    # gợi ý chứa chính từ cần điền (trial: "…used in a trial") → dùng bài chọn nghĩa
    e = rng.choice(exs)
    s, cs, form = e["sentence"], e["char_start"], e["form"]
    return {"kind": "fill", "type": "fill", "word": word, "prompt": s[:cs] + BLANK + s[cs + len(form):],
            "options": None, "answer": [form], "pos": w["pos"],
            "hint": {"first_letter": form[0].lower(), "meaning": meaning},
            "reading_id": e["reading_id"], "reading_title": e.get("reading_title")}


def public(item: dict) -> dict:
    """Phần gửi cho người học trước khi nộp: bỏ đáp án; câu điền từ bỏ cả từ gốc (thường trùng dạng trong câu)
    và tên bài đọc (đôi khi chứa chính từ cần điền)."""
    hidden = {"answer", "word", "reading_title"} if item["kind"] == "fill" else {"answer"}
    return {k: v for k, v in item.items() if k not in hidden}


def grade_item(item: dict, answer) -> bool:
    return grade({"type": item["type"], "options": item.get("options"), "answer": item["answer"]}, answer)
