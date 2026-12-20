"""Từ khó trong bài đọc: từ NGSL có cấp ≥ cấp bài (NGSL gần như không có C1/C2 nên "cao hơn" làm bài B2 trống),
ưu tiên cấp cao rồi thứ hạng tần suất; mỗi từ gốc một lần; kèm nghĩa (như thẻ từ vựng)."""
import json
import re
import sqlite3

from src.kb.store import get_word
from src.vocab.items import card_meaning

_ORDER = {"A1": 0, "A2": 1, "B1": 2, "B2": 3, "C1": 4, "C2": 5}
_TOKEN = re.compile(r"[A-Za-z]+(?:'[a-z]+)?")


def hard_words(con: sqlite3.Connection, text: str, level: str, max_n: int) -> list[dict]:
    floor = _ORDER.get(level, 1)
    forms: dict[str, tuple[str, str, int]] = {}
    for w, cefr, rank, fs in con.execute("SELECT word, cefr, rank, forms FROM vocab WHERE cefr IS NOT NULL"):
        if _ORDER.get(cefr, -1) >= floor:
            for f in json.loads(fs or "[]") or [w]:
                forms.setdefault(f.casefold(), (w, cefr, rank or 10**6))
    seen: dict[str, dict] = {}
    for m in _TOKEN.finditer(text):
        hit = forms.get(m.group().casefold())
        if hit and hit[0] not in seen:
            seen[hit[0]] = {"word": hit[0], "form": m.group(), "cefr": hit[1], "rank": hit[2]}
    picked = sorted(seen.values(), key=lambda x: (-_ORDER[x["cefr"]], x["rank"], x["word"]))[:max_n]
    return [{"word": x["word"], "form": x["form"], "cefr": x["cefr"], "meaning": card_meaning(get_word(con, x["word"]))}
            for x in picked]
