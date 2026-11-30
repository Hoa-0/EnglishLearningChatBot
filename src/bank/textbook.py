"""Bài tập từ giáo trình (ngày 4): sinh bài K12 (sắp xếp câu) và K11 (che từ nối) từ đoạn văn mẫu,
tính độ khó theo nguồn, kiểm tra bài nhập tay.

Các hàm không đọc file; scripts/build_textbook_bank.py lo phần đọc/ghi.
"""
import random
import re

from src.bank.m2 import ConnectiveRule

TYPES = ("choose", "mcq4", "fill", "fix", "order")
ORDER_PROMPT = "Sắp xếp các câu thành một đoạn văn hợp lý."
BLANK = "___"

# Chữ viết tắt hay gặp: dấu chấm sau chúng không kết thúc câu
_ABBREV = {"mr", "mrs", "ms", "dr", "st", "prof", "jr", "sr", "vs", "etc", "e.g", "i.e", "no", "p"}
_END = re.compile(r"[.!?]['\")\]]*\s+(?=['\"(\[]?[A-Z0-9])")


# --- tách câu ----------------------------------------------------------
def split_sentences(text: str) -> list[str]:
    text = " ".join(text.split())
    out, start = [], 0
    for m in _END.finditer(text):
        before = text[start:m.start() + 1].rstrip(".").split()
        last = before[-1].lower().rstrip(".") if before else ""
        if text[m.start()] == "." and last in _ABBREV:
            continue
        out.append(text[start:m.end()].strip())
        start = m.end()
    if text[start:].strip():
        out.append(text[start:].strip())
    return out


# --- độ khó ------------------------------------------------------------
def difficulty_for(source: dict, cfg: dict) -> float:
    table, book = cfg["difficulty"], source["book"]
    if book == "bissonnette":
        return table[book][int(source["volume"]) - 1]
    if book == "british_council":
        return table[book][source["level"]]
    return table[book]


def _cefr(source: dict) -> str | None:
    level = source.get("level")
    return level[:2] if level else None


# --- K12: sắp xếp câu ----------------------------------------------------
def order_exercise(paragraph: str, source: dict, difficulty: float, rng: random.Random,
                   cfg: dict, kc: str) -> dict | None:
    """Đoạn 4–8 câu: dùng cả đoạn. Đoạn dài hơn: chỉ lấy câu chủ đề và các câu liền sau
    (order_lead câu) — cắt khúc giữa đoạn thường không có thứ tự duy nhất."""
    sents = split_sentences(paragraph)
    lo, hi = cfg["order_sentences"]
    if len(sents) < lo:
        return None
    source = dict(source)
    if len(sents) > hi:
        sents = sents[:cfg["order_lead"]]
        source["sentences"] = f"1-{len(sents)}"
    options = list(sents)
    while options == sents:                      # đủ 4 câu nên gần như luôn khác ngay lần đầu
        rng.shuffle(options)
    return {"kc": kc, "type": "order", "prompt": ORDER_PROMPT, "options": options, "answer": sents,
            "difficulty": difficulty, "cefr": _cefr(source), "source": source}


# --- K11: che từ nối ------------------------------------------------------
# Từ nối một chữ đứng sau mạo từ/từ hạn định là danh từ: "for a while", "all the while"
_DETERMINER_BEFORE = re.compile(r"\b(a|an|the|this|that)\s+$", re.IGNORECASE)


def _find_connectives(text: str, words) -> list[tuple[int, int]]:
    """Vị trí các từ nối (cụm dài trước), không chồng nhau, không nằm trong từ khác,
    không phải danh từ đứng sau mạo từ."""
    taken, spans = set(), []
    for w in sorted(words, key=len, reverse=True):
        pat = re.compile(r"(?<![A-Za-z'-])" + re.escape(w) + r"(?![A-Za-z'-])", re.IGNORECASE)
        for m in pat.finditer(text):
            span = range(m.start(), m.end())
            if " " not in w and _DETERMINER_BEFORE.search(text[:m.start()]):
                continue
            if not taken.intersection(span):
                taken.update(span)
                spans.append((m.start(), m.end()))
    return sorted(spans)


def _distractors(answer: str, rule: ConnectiveRule, rng: random.Random, n: int = 3) -> list[str] | None:
    """n từ nối không cùng nghĩa với đáp án và không cùng nghĩa với nhau, để chỉ một phương án đúng.
    Dùng nhóm nghĩa (connective_meanings) nếu có; nếu không, dùng nhóm đồng nghĩa."""
    if rule.meaning_of:
        used = set(rule.meanings_of(answer))
        pool = sorted(w for w in rule.words if w != answer.lower())
        rng.shuffle(pool)
        picks = []
        for w in pool:
            m = rule.meanings_of(w)
            if not (m & used):
                picks.append(w)
                used |= m
                if len(picks) == n:
                    return picks
        return None
    by_group: dict = {}
    for w in sorted(rule.words):
        if w == answer.lower() or rule.same_group(w, answer):
            continue
        by_group.setdefault(rule.group_of.get(w, ("solo", w)), []).append(w)
    if len(by_group) < n:
        return None
    groups = rng.sample(sorted(by_group, key=str), n)
    return [rng.choice(by_group[g]) for g in groups]


def _match_case(word: str, like: str) -> str:
    return word[0].upper() + word[1:] if like[0].isupper() else word.lower()


def connective_cloze(paragraph: str, source: dict, difficulty: float, rng: random.Random,
                     rule: ConnectiveRule) -> list[dict]:
    """Mỗi từ nối thành một bài mcq4. Đề = câu đứng trước (ngữ cảnh) + câu chứa chỗ trống."""
    sents = split_sentences(paragraph)
    items = []
    for i, sent in enumerate(sents):
        for start, end in _find_connectives(sent, rule.words):
            answer = sent[start:end]
            picks = _distractors(answer, rule, rng)
            if picks is None:
                continue
            options = [answer] + [_match_case(w, answer) for w in picks]
            rng.shuffle(options)
            target = sent[:start] + BLANK + sent[end:]
            prompt = f"{sents[i - 1]} {target}" if i > 0 else target
            items.append({"kc": rule.kc, "type": "mcq4", "prompt": prompt,
                          "options": options, "answer": answer, "difficulty": difficulty,
                          "cefr": _cefr(source),
                          "source": dict(source, connective=answer.lower(), sentence=i + 1)})
    return items


# --- kiểm tra bài nhập tay -------------------------------------------------
def validate_item(item: dict) -> list[str]:
    errs = []
    for key in ("kc", "type", "prompt", "answer", "source"):
        if not item.get(key):
            errs.append(f"thiếu {key}")
    if errs:
        return errs
    kind, ans, opts = item["type"], item["answer"], item.get("options")
    if kind not in TYPES:
        errs.append(f"dạng bài lạ: {kind}")
    if not item["source"].get("book") or not item["source"].get("url"):
        errs.append("source thiếu book hoặc url")
    if kind == "fill" and BLANK not in item["prompt"]:
        errs.append(f"bài fill phải có chỗ trống {BLANK}")
    if kind in ("mcq4", "choose"):
        need = 4 if kind == "mcq4" else 2
        if not opts or len(opts) != need:
            errs.append(f"{kind} cần đúng {need} phương án")
        if not opts or ans not in opts:
            errs.append("đáp án không nằm trong các phương án")
    if kind == "order" and (not opts or sorted(opts) != sorted(ans)):
        errs.append("order: phương án phải là hoán vị của đáp án")
    return errs
