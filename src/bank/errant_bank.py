"""Biến câu một lỗi (từ m2.py) thành bài tập `choose` / `fix` có độ khó và nguồn.

Các hàm ở đây không đọc file; script scripts/build_errant_bank.py lo phần đọc/ghi.
"""
import random
import re

from src.bank.m2 import Variant

# Bảng chuẩn hóa dấu câu giống json_to_m2.py của BEA-2019, để câu M2 khớp lại với bài gốc
_NORM = {ord(k): v for k, v in {
    "’": "'", "´": "'", "‘": "'", "′": "'", "`": "'",
    "“": '"', "”": '"', "˝": '"', "¨": '"', "„": '"', "『": '"', "』": '"',
    "–": "-", "—": "-", "―": "-", "¬": "-",
    "、": ",", "，": ",", "：": ":", "；": ";", "？": "?", "！": "!",
    "ِ": " ", "​": " ",
}.items()}

# Ký tự được phép trong câu bài tập: chữ, số, dấu câu thường gặp, ký hiệu tiền
_ALLOWED = re.compile(r"[A-Za-z0-9 .,!?;:'\"()\-%$£€&/+]+")

CHOOSE_PROMPT = "Chọn câu viết đúng."


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text.translate(_NORM))


# --- dò câu M2 vào bài viết gốc ----------------------------------------
def align_essays(sent_tokens: list[list[str]], essay_texts: list[str]) -> list[int]:
    """Trả về chỉ số bài viết của từng câu. File M2 sinh từ JSON theo đúng thứ tự,
    nên đi tuần tự: câu phải khớp ngay tại vị trí hiện tại, hết bài thì sang bài sau."""
    texts = [_squash(t) for t in essay_texts]
    e, pos, out = 0, 0, []
    for n, toks in enumerate(sent_tokens):
        s = _squash("".join(toks))
        while e < len(texts) and not texts[e].startswith(s, pos):
            if pos < len(texts[e]):
                raise ValueError(f"Không khớp câu {n} với bài {e} tại ký tự {pos}")
            e, pos = e + 1, 0
        if e == len(texts):
            raise ValueError(f"Không khớp câu {n}: đã hết bài viết")
        out.append(e)
        pos += len(s)
    return out


# --- lọc ---------------------------------------------------------------
def _balanced(text: str) -> bool:
    """Ngoặc đơn cân và đúng thứ tự, ngoặc kép chẵn. Câu không cân thường là mảnh bị cắt từ câu dài."""
    depth = 0
    for ch in text:
        depth += {"(": 1, ")": -1}.get(ch, 0)
        if depth < 0:
            return False
    return depth == 0 and text.count('"') % 2 == 0


def is_clean(text: str, cfg: dict) -> bool:
    n = len(text.split())
    return (cfg["min_words"] <= n <= cfg["max_words"]
            and _ALLOWED.fullmatch(text) is not None
            and _balanced(text))


# --- độ khó ------------------------------------------------------------
def difficulty_for(corpus: str, level: str | None, cfg: dict) -> float:
    key = f"{corpus}_{level}" if level else corpus
    return cfg["difficulty"][key]


# --- sinh bài ----------------------------------------------------------
def make_exercises(v: Variant, meta: dict, difficulty: float, rng: random.Random) -> list[dict]:
    source = {"corpus": meta["corpus"], "file": meta["file"], "essay_id": meta["essay_id"],
              "sentence": v.sentence_index, "errant": v.etype}
    if v.relabel:
        source["relabel"] = v.relabel
    common = {"kc": v.kc, "difficulty": difficulty, "cefr": meta.get("cefr"), "source": source}
    options = [v.wrong, v.correct]
    rng.shuffle(options)
    choose = {"type": "choose", "prompt": CHOOSE_PROMPT, "options": options, "answer": v.correct, **common}
    fix = {"type": "fix", "prompt": v.wrong, "options": None, "answer": v.correct, **common}
    return [choose, fix]


def dedupe(items: list[tuple[Variant, dict]]) -> list[tuple[Variant, dict]]:
    """Giữ lần xuất hiện đầu tiên của mỗi cặp (KC, câu sai)."""
    seen, out = set(), []
    for v, meta in items:
        key = (v.kc, v.wrong)
        if key not in seen:
            seen.add(key)
            out.append((v, meta))
    return out
