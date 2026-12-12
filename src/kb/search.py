"""Truy xuất kho tri thức bằng BM25 tự viết (không thêm thư viện), chạy trong bộ nhớ trên CPU.

Tách từ cho cả tiếng Việt và tiếng Anh: chữ thường; mỗi token thêm bản bỏ dấu (gõ không dấu vẫn tìm được); thêm
cặp token liền nhau (`mạo_từ`, `mao_tu`) vì từ tiếng Việt thường gồm hai âm tiết; dạng chia tiếng Anh thêm lemma
theo bảng dạng của NGSL (went → go). Tên và từ khóa của mục được lặp `title_weight` lần để nặng hơn thân bài.
"""
import json
import math
import re
import sqlite3
import unicodedata
from collections import Counter
from dataclasses import dataclass

from src.kb.grammar import card_search_text
from src.kb.store import list_cards

TOKEN = re.compile(r"[^\W_]+(?:'[^\W_]+)*")
DEFAULT_KINDS = frozenset({"grammar", "vocab"})


def strip_accents(s: str) -> str:
    s = s.replace("đ", "d").replace("Đ", "D")
    return "".join(ch for ch in unicodedata.normalize("NFD", s) if unicodedata.category(ch) != "Mn")


def tokenize(text: str, lemmas: dict[str, str] | None = None) -> list[str]:
    words = TOKEN.findall(unicodedata.normalize("NFC", (text or "").lower().replace("’", "'")))
    out = []
    for w in words:
        out.append(w)
        plain = strip_accents(w)
        if plain != w:
            out.append(plain)
        if lemmas and w in lemmas and lemmas[w] != w:
            out.append(lemmas[w])
    for a, b in zip(words, words[1:]):
        out.append(f"{a}_{b}")
        plain = f"{strip_accents(a)}_{strip_accents(b)}"
        if plain != out[-1]:
            out.append(plain)
    return out


@dataclass
class Hit:
    id: str
    kind: str
    title: str
    score: float
    snippet: str
    kc: str | None
    cefr: str | None
    label: str | None = None     # nhãn đi kèm snippet (nghĩa tiếng Việt do máy sinh, chưa kiểm)


class Index:
    def __init__(self, docs, tfs, dls, df, k1, b, lemmas, max_query_chars):
        self.docs, self.tfs, self.dls, self.df = docs, tfs, dls, df
        self.k1, self.b, self.lemmas, self.max_query_chars = k1, b, lemmas, max_query_chars
        self.n = len(docs)
        self.avgdl = (sum(dls) / self.n) if self.n else 0.0
        self.ids = {d["id"]: i for i, d in enumerate(docs)}

    @classmethod
    def build(cls, docs: list[dict], k1: float, b: float, title_weight: int, lemmas: dict[str, str],
              max_query_chars: int = 200) -> "Index":
        tfs, dls, df = [], [], Counter()
        for d in docs:
            toks = tokenize(d["fields"].get("title", ""), lemmas) * title_weight
            toks += tokenize(d["fields"].get("body", ""), lemmas)
            tf = Counter(toks)
            tfs.append(tf)
            dls.append(len(toks))
            df.update(tf.keys())
        return cls(docs, tfs, dls, df, k1, b, lemmas, max_query_chars)

    def _idf(self, t: str) -> float:
        n = self.df.get(t, 0)
        return math.log(1 + (self.n - n + 0.5) / (n + 0.5))

    def search(self, query: str, kinds: set[str] | None = None, kc: str | None = None, cefr: str | None = None,
               k: int = 10, exclude: set[str] | None = None) -> list[Hit]:
        query = (query or "")[: self.max_query_chars]
        terms = set(tokenize(query, self.lemmas))
        if not terms or not self.n:
            return []
        kinds = set(kinds) if kinds else DEFAULT_KINDS
        exclude = exclude or set()
        terms = [t for t in terms if t in self.df]
        idf = {t: self._idf(t) for t in terms}
        scored = []
        for i, d in enumerate(self.docs):
            if d["kind"] not in kinds or d["id"] in exclude or (kc and d["kc"] != kc) or (cefr and d["cefr"] != cefr):
                continue
            tf, norm = self.tfs[i], self.k1 * (1 - self.b + self.b * self.dls[i] / (self.avgdl or 1))
            s = sum(idf[t] * tf[t] * (self.k1 + 1) / (tf[t] + norm) for t in terms if t in tf)
            if s > 0:
                scored.append((s, i))
        # Truy vấn chỉ gồm đúng một từ có trong danh sách từ vựng (kể cả dạng chia) → mục từ đó lên đầu.
        words = TOKEN.findall(query.lower().replace("’", "'"))
        exact = None
        if len(words) == 1:
            exact = self.ids.get("vocab:" + self.lemmas.get(words[0], words[0]))
        scored.sort(key=lambda x: (x[1] != exact, -x[0], x[1]))
        return [Hit(self.docs[i]["id"], self.docs[i]["kind"], self.docs[i]["title"], round(s, 4),
                    self.docs[i]["snippet"], self.docs[i]["kc"], self.docs[i]["cefr"], self.docs[i].get("label"))
                for s, i in scored[:k]]


MACHINE_LABEL = "do mô hình sinh, chưa kiểm"


def docs_from_db(con: sqlite3.Connection, include_unreviewed: bool) -> tuple[list[dict], dict[str, str]]:
    """Thẻ ngữ pháp + mục từ. Bài đọc KHÔNG đưa vào chỉ mục: chưa có giao diện (P6), mà văn bản dài làm dựng chỉ
    mục chậm gấp 10 lần và kéo lệch độ dài trung bình của BM25."""
    docs, lemmas = [], {}
    for c in list_cards(con, include_unreviewed=include_unreviewed):
        docs.append({"id": c["id"], "kind": "grammar", "title": c["title"], "fields": card_search_text(c),
                     "kc": c["kc"], "cefr": c["cefr"], "snippet": c["rule"]})
    for r in con.execute("SELECT word, cefr, pos, definition_en, example_en, meaning_vi, meaning_vi_source, "
                         "meaning_vi_reviewed, forms FROM vocab"):
        forms = json.loads(r["forms"])
        for f in forms:
            if f != r["word"]:
                lemmas.setdefault(f, r["word"])
        title = " ".join([r["word"], *forms, r["meaning_vi"] or ""])
        body = " ".join([r["definition_en"] or "", r["example_en"] or "", " ".join(json.loads(r["pos"]))])
        docs.append({"id": f"vocab:{r['word']}", "kind": "vocab", "title": r["word"],
                     "fields": {"title": title, "body": body}, "kc": None, "cefr": r["cefr"],
                     "snippet": r["meaning_vi"] or r["definition_en"] or "",
                     "label": MACHINE_LABEL if r["meaning_vi"] and r["meaning_vi_source"] == "qwen"
                     and not r["meaning_vi_reviewed"] else None})
    return docs, lemmas


def build_index(con: sqlite3.Connection, settings: dict, include_unreviewed: bool = False) -> Index:
    kb = settings["kb"]
    docs, lemmas = docs_from_db(con, include_unreviewed)
    return Index.build(docs, kb["bm25_k1"], kb["bm25_b"], kb["title_weight"], lemmas, kb["max_query_chars"])
