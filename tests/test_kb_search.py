"""Truy xuất BM25 của kho tri thức + kiểm tra bộ câu hỏi đánh giá."""
from collections import Counter

import yaml

from src.config import ROOT, load_edges, load_kcs, load_settings
from src.db import connect, create_schema, load_graph
from src.kb.search import Index, build_index, strip_accents, strip_query_phrases, tokenize
from src.kb.store import write_kb

QUESTIONS = ROOT / "data" / "curated" / "kb_eval_questions.yaml"


def test_eval_questions_valid():
    qs = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))
    assert len(qs) == 50
    assert Counter(q["group"] for q in qs) == {"grammar": 30, "vocab_en_vi": 10, "vocab_vi_en": 10}
    codes = {k["code"] for k in load_kcs()}
    per_kc = Counter(q["relevant"][0].split(":")[1] for q in qs if q["group"] == "grammar")
    assert set(per_kc) == codes and min(per_kc.values()) >= 2
    for q in qs:
        for rid in q["relevant"]:
            kind, key = rid.split(":", 1)
            assert kind in ("grammar", "vocab") and (kind != "grammar" or key in codes)


def test_strip_accents():
    assert strip_accents("Mạo từ đếm được") == "Mao tu dem duoc"


def test_tokenize_vietnamese_bigrams_and_unaccented():
    t = tokenize("mạo từ")
    assert {"mạo", "mao", "từ", "tu", "mạo_từ", "mao_tu"} <= set(t)


def test_tokenize_lemma():
    t = tokenize("Went", {"went": "go"})
    assert "went" in t and "go" in t


def test_tokenize_keeps_english_apostrophe():
    assert "don't" in tokenize("I don't know")


def _doc(id, kind, title, body, kc=None, cefr=None):
    return {"id": id, "kind": kind, "title": title, "fields": {"title": title, "body": body}, "kc": kc,
            "cefr": cefr, "snippet": body[:40]}


DOCS = [
    _doc("grammar:K5", "grammar", "Mạo từ a an the", "Danh từ đếm được số ít cần mạo từ", "K5", "A1"),
    _doc("grammar:K4", "grammar", "Chia động từ", "Chủ ngữ số ít thêm s", "K4", "A1"),
    _doc("grammar:K8", "grammar", "Giới từ", "interested in, on Monday", "K8", "B1"),
    _doc("vocab:avoid", "vocab", "avoid", "to stay away from something tránh", None, "A2"),
    _doc("vocab:go", "vocab", "go", "to move or travel đi", None, "A1"),
    _doc("vocab:book", "vocab", "book", "thing with pages sách", None, "A1"),
    _doc("reading:ose:a-ele", "reading", "Amazon", "the river and the forest", None, "A2"),
]
LEMMAS = {"avoided": "avoid", "went": "go", "books": "book"}


def _index():
    return Index.build(DOCS, k1=1.2, b=0.75, title_weight=3, lemmas=LEMMAS)


def test_search_unaccented_query_finds_card():
    assert _index().search("mao tu")[0].id == "grammar:K5"


def test_search_exact_word_first():
    assert _index().search("AVOIDED")[0].id == "vocab:avoid"
    assert _index().search("went")[0].id == "vocab:go"


QDOCS = DOCS + [
    _doc("grammar:K7", "grammar", "Chọn từ say tell", "say nói điều gì, tell bảo ai", "K7", "A2"),
    _doc("vocab:differ", "vocab", "differ khác nhau", "to be unlike", None, "B1"),
    _doc("vocab:mean", "vocab", "mean nghĩa là", "to have a meaning", None, "A1"),
    _doc("vocab:the", "vocab", "the", "definite article", None, "A1"),
]
RANKS = {"avoid": 851, "go": 40, "book": 300, "differ": 1500, "mean": 120, "the": 1}


def _qindex(stop=("nghĩa là gì", "khác nhau", "chỗ nào")):
    return Index.build(QDOCS, k1=1.2, b=0.75, title_weight=3, lemmas=LEMMAS, query_stopwords=stop,
                       ranks=RANKS, exact_min_rank=300)


def test_strip_query_phrases_accent_insensitive():
    assert strip_query_phrases("Say với tell KHAC NHAU chỗ nào?", ["khác nhau", "chỗ nào"]) == "say với tell ?"
    assert strip_query_phrases("từ nối khác", ["khác nhau"]) == "từ nối khác"


def test_search_ignores_question_phrases():
    ids = [h.id for h in _qindex().search("say với tell khác nhau chỗ nào")]
    assert ids[0] == "grammar:K7" and "vocab:differ" not in ids
    assert "vocab:differ" in [h.id for h in _qindex(stop=()).search("say với tell khác nhau chỗ nào")]


def test_search_single_english_word_in_vietnamese_question_first():
    assert _qindex().search("avoid nghĩa là gì")[0].id == "vocab:avoid"
    assert _qindex().search("từ avoided dùng sao")[0].id == "vocab:avoid"


def test_search_exact_boost_skips_common_and_multiple_words():
    assert _qindex().search("khi nào dùng the mạo từ")[0].id == "grammar:K5"    # the: thứ hạng 1 < 300
    assert _qindex().search("the")[0].id == "vocab:the"                         # chỉ một từ: vẫn lên đầu
    assert _qindex().search("say với tell")[0].id == "grammar:K7"              # nhiều từ tiếng Anh: không ưu tiên


def test_search_filters():
    idx = _index()
    assert {h.kind for h in idx.search("the", kinds={"vocab"})} <= {"vocab"}
    assert all(h.kc == "K5" for h in idx.search("mạo từ chia động từ", kc="K5"))
    assert all(h.cefr == "B1" for h in idx.search("giới từ mạo từ", cefr="B1"))
    assert "reading:ose:a-ele" not in [h.id for h in idx.search("river forest")]
    assert idx.search("river forest", kinds={"reading"})[0].id == "reading:ose:a-ele"


def test_search_empty_and_punctuation_and_long():
    idx = _index()
    assert idx.search("") == [] and idx.search("?!...") == [] and idx.search("   ") == []
    assert isinstance(idx.search("mạo từ " * 1000), list)


def test_search_respects_k():
    assert len(_index().search("a the mạo từ chia động từ giới từ", k=2)) <= 2


def test_bm25_prefers_rarer_term():
    docs = [_doc("vocab:x", "vocab", "x", "common common rare"), _doc("vocab:y", "vocab", "y", "common common"),
            _doc("vocab:z", "vocab", "z", "common")]
    idx = Index.build(docs, k1=1.2, b=0.75, title_weight=3, lemmas={})
    assert idx.search("common rare")[0].id == "vocab:x"


def test_build_index_hides_unreviewed(tmp_path):
    con = connect(tmp_path / "kb.db")
    create_schema(con)
    load_graph(con, load_kcs(), load_edges())
    card = {"id": "grammar:K5", "kc": "K5", "title": "Dùng mạo từ a / an / the", "name": "Mạo từ", "cefr": "A1",
            "criterion": "grammar", "rule": "r", "points": [], "pairs": [], "cause_vi": "c",
            "keywords_vi": ["mạo từ"], "keywords_en": ["article"], "see_also": [], "sources": ["s"],
            "reviewed": False}
    write_kb(con, [card], [{"word": "go", "rank": 1, "pos": [], "cefr": "A1", "cefr_by_pos": [],
                            "definition_en": "to move", "example_en": None, "forms": ["go", "went"]}], [],
             {"go": {"meaning_vi": "đi", "source": "qwen", "reviewed": False}})
    s = load_settings()
    assert "grammar:K5" not in [h.id for h in build_index(con, s).search("mạo từ")]
    assert build_index(con, s, include_unreviewed=True).search("mạo từ")[0].id == "grammar:K5"
    assert build_index(con, s).search("đi")[0].id == "vocab:go"         # nghĩa tiếng Việt được đánh chỉ mục
    assert build_index(con, s).search("went")[0].id == "vocab:go"


def test_build_index_leaves_out_readings(tmp_path):
    con = connect(tmp_path / "kb.db")
    create_schema(con)
    load_graph(con, load_kcs(), load_edges())
    write_kb(con, [], [{"word": "river", "rank": 1, "pos": [], "cefr": "A1", "cefr_by_pos": [],
                        "definition_en": "a long natural flow of water", "example_en": None, "forms": ["river"]}],
             [{"id": "reading:ose:a-ele", "title": "Amazon", "text": "the river " * 300, "words": 600, "cefr": "A2",
               "level_note": "n"}], {})
    idx = build_index(con, load_settings())
    assert "reading:ose:a-ele" not in idx.ids and idx.n == 1
