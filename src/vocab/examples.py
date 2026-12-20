"""Câu ví dụ cho bài điền từ: lấy câu trong bài đọc OneStopEnglish (CC BY-SA 4.0) có chứa một dạng của từ.

Quy tắc: câu dài example_min_words–example_max_words từ; dạng từ chỉ xuất hiện một lần trong câu; bỏ khi dạng từ
viết hoa giữa câu (thường là tên riêng). Ưu tiên bài đọc cùng cấp (vocab.reading_level), thiếu thì cấp liền kề.
Mỗi từ giữ tối đa examples_per_word câu, ngắn nhất trước (hòa: theo mã bài đọc rồi vị trí).
"""
import json
import re
import sqlite3
from collections import defaultdict

_TOKEN = re.compile(r"[A-Za-z]+(?:'[a-z]+)?")
_BOUNDARY = re.compile(r"(?:(?<=[.?!])|(?<=[.?!][\"”’']))\s+")
_READING_LEVELS = ["A2", "B1", "B2"]


def split_sentences(text: str) -> list[str]:
    out = []
    for line in text.split("\n"):
        out += [s.strip() for s in _BOUNDARY.split(line) if s.strip()]
    return out


def _level_order(preferred: str) -> list[str]:
    i = _READING_LEVELS.index(preferred) if preferred in _READING_LEVELS else 0
    return sorted(_READING_LEVELS, key=lambda lv: (abs(_READING_LEVELS.index(lv) - i), _READING_LEVELS.index(lv)))


def find_examples(words: list[dict], readings: list[dict], cfg: dict) -> list[dict]:
    by_form: dict[str, set[str]] = defaultdict(set)
    forms_of: dict[str, set[str]] = {}
    for w in words:
        forms_of[w["word"]] = {f.casefold() for f in (w.get("forms") or [w["word"]])}
        for f in forms_of[w["word"]]:
            by_form[f].add(w["word"])
    lo, hi = cfg["example_min_words"], cfg["example_max_words"]

    cands: dict[str, list[tuple]] = defaultdict(list)          # word -> (len, reading_id, pos, row)
    for r in readings:
        pos = 0
        for sent in split_sentences(r["text"]):
            pos += 1
            toks = list(_TOKEN.finditer(sent))
            if not lo <= len(toks) <= hi:
                continue
            hits: dict[str, list] = defaultdict(list)
            for i, m in enumerate(toks):
                for wd in by_form.get(m.group().casefold(), ()):
                    hits[wd].append((i, m))
            for wd, ms in hits.items():
                if len(ms) != 1:
                    continue
                i, m = ms[0]
                if i > 0 and m.group()[0].isupper():
                    continue
                row = {"word": wd, "sentence": sent, "form": m.group(), "char_start": m.start(),
                       "reading_id": r["id"], "cefr": r["cefr"]}
                cands[wd].append((len(sent), r["id"], pos, row))

    out = []
    for w in words:
        pool = cands.get(w["word"])
        if not pool:
            continue
        chosen: list[dict] = []
        for lv in _level_order(cfg["reading_level"].get(w["cefr"], "A2")):
            for c in sorted(x for x in pool if x[3]["cefr"] == lv):
                if len(chosen) >= cfg["examples_per_word"]:
                    break
                chosen.append(c[3])
        out += chosen
    return out


def build_examples(con: sqlite3.Connection, settings: dict) -> dict[str, tuple[int, int]]:
    cfg = settings["vocab"]
    levels = cfg["levels"]
    words = [{"word": r[0], "cefr": r[1], "forms": json.loads(r[2] or "[]")} for r in con.execute(
        f"SELECT word, cefr, forms FROM vocab WHERE cefr IN ({','.join('?' * len(levels))})", levels)]
    readings = [{"id": r[0], "cefr": r[1], "text": json.loads(r[2]).get("text", "")} for r in con.execute(
        "SELECT id, cefr, body FROM kb_item WHERE kind = 'reading' ORDER BY id")]
    rows = find_examples(words, readings, cfg)
    with con:
        con.execute("DELETE FROM vocab_example")
        con.executemany("INSERT INTO vocab_example(word, sentence, form, char_start, reading_id, cefr) "
                        "VALUES (:word, :sentence, :form, :char_start, :reading_id, :cefr)", rows)
    have = {r["word"] for r in rows}
    return {lv: (sum(1 for w in words if w["cefr"] == lv and w["word"] in have),
                 sum(1 for w in words if w["cefr"] == lv)) for lv in levels}


def examples_for(con: sqlite3.Connection, word: str) -> list[dict]:
    return [dict(r) for r in con.execute(
        "SELECT e.*, k.title AS reading_title FROM vocab_example e LEFT JOIN kb_item k ON k.id = e.reading_id "
        "WHERE e.word = ? ORDER BY length(e.sentence), e.reading_id, e.rowid", (word,))]
