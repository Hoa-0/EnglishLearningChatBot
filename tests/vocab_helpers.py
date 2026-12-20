"""Tiện ích dựng DB nhỏ cho test luyện từ vựng (không phụ thuộc data/raw)."""
from src.kb.store import write_kb
from tests.personal_helpers import make_db


def word(w, rank, cefr, pos=("noun",), forms=None, vi=None, reviewed=0, source="qwen", definition=None):
    return {"word": w, "rank": rank, "pos": list(pos), "cefr": cefr,
            "cefr_by_pos": [(p, cefr) for p in pos] if cefr else [],
            "definition_en": definition or f"about{w}", "example_en": None, "forms": forms or [w, w + "s"],
            "_vi": vi if vi is not None else f"tu{w}", "_reviewed": reviewed, "_source": source}


def reading(id_, cefr, text, title=None):
    return {"id": id_, "title": title or id_, "text": text, "words": len(text.split()), "cefr": cefr, "level_note": "n"}


A2_NOUNS = ["accident", "apple", "bank", "beach", "bird", "book", "bread", "bridge", "car", "cat", "chair", "church",
            "city", "cloud", "coffee", "door", "egg", "farm", "field", "fish", "flower", "garden", "hill", "horse",
            "house", "motorbike"]
A2_VERBS = ["arrive", "borrow", "carry", "climb", "dance", "enjoy", "finish", "follow"]
VI = {"car": ("xe hơi", 1, "qwen"), "motorbike": ("xe máy", 0, "qwen"), "apple": ("quả táo", 0, "manual")}


def _words():
    out, rank = [], 1
    for w in ["big", "cold", "hot", "small"]:
        out.append(word(w, rank, "A1", pos=("adjective",)))
        rank += 1
    for w in A2_NOUNS:
        vi, rev, src = VI.get(w, (None, 0, "qwen"))
        out.append(word(w, rank, "A2", vi=vi, reviewed=rev, source=src))
        rank += 1
    for w in A2_VERBS:
        out.append(word(w, rank, "A2", pos=("verb",), forms=[w, w + "s", w + "ed", w + "ing"]))
        rank += 1
    for w in ["advice", "argument", "budget"]:
        out.append(word(w, rank, "B1"))
        rank += 1
    out.append(word("abandon", rank, "B2", pos=("verb",), forms=["abandon", "abandons", "abandoned"]))
    out.append(word("consensus", rank + 1, "B2"))
    out.append(word("paradigm", rank + 2, "C1"))
    out.append(word("zzz", rank + 3, None))
    return out


WORDS = _words()


def _sentence(form):
    return f"Yesterday my good friend saw the {form} near the old station in our town."


READINGS = [
    reading("reading:ose:t-ele", "A2", " ".join(_sentence(f) for f in ["accident", "apples", "bank", "car", "birds"])
            + " We will arrive at the small school before the long lesson starts today."),
    reading("reading:ose:t-int", "B1", "My teacher gave me some useful advice about the long exam last week."),
    reading("reading:ose:t-adv", "B2", "The people decided to abandon the old plan after a very long meeting."),
]


def load_words(con, words=None, readings=None):
    words = WORDS if words is None else words
    vi = {w["word"]: {"meaning_vi": w["_vi"], "source": w["_source"], "reviewed": bool(w["_reviewed"])}
          for w in words if w.get("_vi")}
    write_kb(con, [], words, READINGS if readings is None else readings, vi)
    return con


def make_vocab_db(tmp_path, words=None, readings=None, name="v.db"):
    return load_words(make_db(tmp_path, name), words, readings)
