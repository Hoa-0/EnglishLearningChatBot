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
_PIECE = re.compile(r"[^\W_]+(?:'[^\W_]+)*|[^\w\s]")
_ASCII_WORD = re.compile(r"[a-z]+(?:'[a-z]+)*")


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


def strip_query_phrases(query: str, phrases) -> str:
    """Bỏ các cụm từ hỏi tiếng Việt ("nghĩa là gì", "khác nhau"…) khỏi câu hỏi, so trên bản bỏ dấu, cụm dài trước.
    Các cụm này khớp nghĩa tiếng Việt của mục từ (khác nhau → various, differ) và đẩy mục đúng ra khỏi top."""
    pieces = _PIECE.findall(unicodedata.normalize("NFC", (query or "").lower().replace("’", "'")))
    plain = [strip_accents(p) for p in pieces]
    seqs = sorted({tuple(strip_accents(str(ph).lower()).split()) for ph in phrases or ()} - {()}, key=len, reverse=True)
    out, i = [], 0
    while i < len(pieces):
        hit = next((len(q) for q in seqs if tuple(plain[i:i + len(q)]) == q), 0)
        if hit:
            i += hit
        else:
            out.append(pieces[i])
            i += 1
    return " ".join(out)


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
    def __init__(self, docs, tfs, dls, df, k1, b, lemmas, max_query_chars, query_stopwords=(), ranks=None,
                 exact_min_rank=0):
        self.docs, self.tfs, self.dls, self.df = docs, tfs, dls, df
        self.k1, self.b, self.lemmas, self.max_query_chars = k1, b, lemmas, max_query_chars
        self.query_stopwords, self.ranks, self.exact_min_rank = tuple(query_stopwords), ranks or {}, exact_min_rank
        self.n = len(docs)
        self.avgdl = (sum(dls) / self.n) if self.n else 0.0
        self.ids = {d["id"]: i for i, d in enumerate(docs)}

    @classmethod
    def build(cls, docs: list[dict], k1: float, b: float, title_weight: int, lemmas: dict[str, str],
              max_query_chars: int = 200, query_stopwords=(), ranks: dict[str, int] | None = None,
              exact_min_rank: int = 0) -> "Index":
        tfs, dls, df = [], [], Counter()
        for d in docs:
            toks = tokenize(d["fields"].get("title", ""), lemmas) * title_weight
            toks += tokenize(d["fields"].get("body", ""), lemmas)
            tf = Counter(toks)
            tfs.append(tf)
            dls.append(len(toks))
            df.update(tf.keys())
        return cls(docs, tfs, dls, df, k1, b, lemmas, max_query_chars, query_stopwords, ranks, exact_min_rank)

    def _idf(self, t: str) -> float:
        n = self.df.get(t, 0)
        return math.log(1 + (self.n - n + 0.5) / (n + 0.5))

    def search(self, query: str, kinds: set[str] | None = None, kc: str | None = None, cefr: str | None = None,
               k: int = 10, exclude: set[str] | None = None) -> list[Hit]:
        query = strip_query_phrases((query or "")[: self.max_query_chars], self.query_stopwords)
        terms = set(tokenize(query, self.lemmas))
        if not terms or not self.n:
            return []
        kinds = set(kinds) if kinds else DEFAULT_KINDS
        exclude = exclude or set()
        terms = [t for t in terms if t in self.df]
        idf = {t: self._idf(t) for t in terms}
        scored = []
        for i, d in enumerate(self.docs):
            if not self._allowed(d, kinds, exclude, kc, cefr):
                continue
            tf, norm = self.tfs[i], self.k1 * (1 - self.b + self.b * self.dls[i] / (self.avgdl or 1))
            s = sum(idf[t] * tf[t] * (self.k1 + 1) / (tf[t] + norm) for t in terms if t in tf)
            if s > 0:
                scored.append((s, i))
        exact = self._exact(query)
        if exact is not None and exact not in {i for _, i in scored} \
                and self._allowed(self.docs[exact], kinds, exclude, kc, cefr):
            scored.append((0.0, exact))
        scored.sort(key=lambda x: (x[1] != exact, -x[0], x[1]))
        return [Hit(self.docs[i]["id"], self.docs[i]["kind"], self.docs[i]["title"], round(s, 4),
                    self.docs[i]["snippet"], self.docs[i]["kc"], self.docs[i]["cefr"], self.docs[i].get("label"))
                for s, i in scored[:k]]


    @staticmethod
    def _allowed(d, kinds, exclude, kc, cefr) -> bool:
        return not (d["kind"] not in kinds or d["id"] in exclude or (kc and d["kc"] != kc)
                    or (cefr and d["cefr"] != cefr))

    def _exact(self, query: str) -> int | None:
        """Mục từ được đưa lên đầu: câu hỏi chỉ có một từ và từ đó có trong danh sách từ vựng (kể cả dạng chia);
        hoặc câu hỏi có đúng MỘT từ tiếng Anh thuộc danh sách với thứ hạng ≥ exact_min_rank ("avoid nghĩa là gì").
        Từ quá thông dụng (the, for) không được ưu tiên để câu hỏi ngữ pháp vẫn ra thẻ."""
        words = TOKEN.findall(query.lower())
        if len(words) == 1:
            return self.ids.get("vocab:" + self.lemmas.get(words[0], words[0]))
        found = set()
        for w in words:
            if not _ASCII_WORD.fullmatch(w):
                continue
            lemma = self.lemmas.get(w, w)
            i = self.ids.get("vocab:" + lemma)
            if i is not None and self.ranks.get(lemma, 0) >= self.exact_min_rank:
                found.add(i)
        return found.pop() if len(found) == 1 else None


MACHINE_LABEL = "do mô hình sinh, chưa kiểm"


def docs_from_db(con: sqlite3.Connection, include_unreviewed: bool) -> tuple[list[dict], dict[str, str], dict[str, int]]:
    """Thẻ ngữ pháp + mục từ. Bài đọc KHÔNG đưa vào chỉ mục: chưa có giao diện (P6), mà văn bản dài làm dựng chỉ
    mục chậm gấp 10 lần và kéo lệch độ dài trung bình của BM25."""
    docs, lemmas = [], {}
    for c in list_cards(con, include_unreviewed=include_unreviewed):
        docs.append({"id": c["id"], "kind": "grammar", "title": c["title"], "fields": card_search_text(c),
                     "kc": c["kc"], "cefr": c["cefr"], "snippet": c["rule"]})
    ranks = {}
    for r in con.execute("SELECT word, rank, cefr, pos, definition_en, example_en, meaning_vi, meaning_vi_source, "
                         "meaning_vi_reviewed, forms FROM vocab"):
        forms = json.loads(r["forms"])
        if r["rank"] is not None:
            ranks[r["word"]] = r["rank"]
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
    return docs, lemmas, ranks


def build_index(con: sqlite3.Connection, settings: dict, include_unreviewed: bool = False) -> Index:
    kb = settings["kb"]
    docs, lemmas, ranks = docs_from_db(con, include_unreviewed)
    return Index.build(docs, kb["bm25_k1"], kb["bm25_b"], kb["title_weight"], lemmas, kb["max_query_chars"],
                       kb.get("query_stopwords") or (), ranks, int(kb.get("exact_min_rank", 0)))
