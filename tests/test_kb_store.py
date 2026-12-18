"""Bảng kho tri thức: ghi đè, đọc thẻ (ẩn thẻ chưa kiểm), từ vựng, nghĩa tiếng Việt, lemma."""
import csv

from src.config import load_edges, load_kcs
from src.db import connect, create_schema, load_graph
from src.kb.store import (get_card, get_word, kb_version, lemma_of, list_cards, list_words, read_vi_csv,
                          reviewed_kcs, write_kb)


def _con(tmp_path):
    con = connect(tmp_path / "kb.db")
    create_schema(con)
    load_graph(con, load_kcs(), load_edges())
    return con


def _card(kc, reviewed):
    return {"id": f"grammar:{kc}", "kc": kc, "title": f"Thẻ {kc}", "name": kc, "cefr": "A1", "criterion": "grammar",
            "rule": "r", "points": ["p"], "pairs": [], "cause_vi": "c", "keywords_vi": [], "keywords_en": [],
            "see_also": [], "sources": ["s"], "reviewed": reviewed}


def _word(word, rank, cefr, forms):
    return {"word": word, "rank": rank, "pos": ["verb"], "cefr": cefr, "cefr_by_pos": [("verb", cefr)] if cefr else [],
            "definition_en": f"def {word}", "example_en": None, "forms": forms}


VOCAB = [_word("go", 30, "A1", ["go", "goes", "went", "gone"]), _word("avoid", 900, "A2", ["avoid", "avoided"]),
         _word("book", 200, "A1", ["book", "books"])]
READINGS = [{"id": "reading:ose:a-ele", "title": "A", "text": "x", "words": 1, "cefr": "A2", "level_note": "n"},
            {"id": "reading:ose:a-adv", "title": "A", "text": "y", "words": 1, "cefr": "B2", "level_note": "n"}]


def test_schema_has_kb_tables(tmp_path):
    con = _con(tmp_path)
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"kb_item", "vocab"} <= tables


def test_write_kb_roundtrip(tmp_path):
    con = _con(tmp_path)
    n_kc = con.execute("SELECT COUNT(*) FROM kc").fetchone()[0]
    counts = write_kb(con, [_card("K5", True), _card("K3", False)], VOCAB, READINGS,
                      {"go": {"meaning_vi": "đi", "source": "qwen", "reviewed": False}})
    assert counts == {"grammar": 2, "vocab": 3, "reading": 2}
    assert [c["kc"] for c in list_cards(con)] == ["K5"]
    assert {c["kc"] for c in list_cards(con, include_unreviewed=True)} == {"K3", "K5"}
    assert get_card(con, "K3") is None and get_card(con, "K3", include_unreviewed=True)["rule"] == "r"
    assert reviewed_kcs(con) == {"K5"}
    w = get_word(con, "go")
    assert w["meaning_vi"] == "đi" and w["meaning_vi_source"] == "qwen" and w["meaning_vi_reviewed"] == 0
    assert w["forms"] == ["go", "goes", "went", "gone"] and w["cefr_by_pos"] == [["verb", "A1"]]
    assert get_word(con, "book")["meaning_vi"] is None
    assert con.execute("SELECT COUNT(*) FROM kc").fetchone()[0] == n_kc


def test_write_kb_replaces(tmp_path):
    con = _con(tmp_path)
    assert kb_version(con) is None
    write_kb(con, [_card("K5", True)], VOCAB, READINGS, {})
    v1 = kb_version(con)
    write_kb(con, [_card("K3", True)], VOCAB[:1], [], {})
    assert kb_version(con) not in (None, v1)
    assert [c["kc"] for c in list_cards(con)] == ["K3"]
    assert con.execute("SELECT COUNT(*) FROM vocab").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM kb_item WHERE kind='reading'").fetchone()[0] == 0


def _csv(path, header, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return path


def test_read_vi_csv_review_overrides(tmp_path):
    d = tmp_path / "kb"
    d.mkdir()
    _csv(d / "vocab_vi.csv", ["word", "meaning_vi"], [["go", "đi"], ["avoid", "tránh né"], ["book", "sách"]])
    _csv(d / "vocab_vi_review.csv", ["word", "pos", "definition_en", "meaning_vi", "correct", "fixed"],
         [["avoid", "", "", "tránh né", "0", "tránh"], ["book", "", "", "sách", "1", ""], ["go", "", "", "đi", "", ""]])
    vi = read_vi_csv(d / "vocab_vi.csv")
    assert vi["avoid"] == {"meaning_vi": "tránh", "source": "manual", "reviewed": True}
    assert vi["book"] == {"meaning_vi": "sách", "source": "qwen", "reviewed": True}
    assert vi["go"] == {"meaning_vi": "đi", "source": "qwen", "reviewed": False}
    assert read_vi_csv(tmp_path / "none.csv") == {}


def test_lemma_of(tmp_path):
    con = _con(tmp_path)
    write_kb(con, [], VOCAB, [], {})
    assert lemma_of(con, "Went") == "go"
    assert lemma_of(con, "avoid,") == "avoid"
    assert lemma_of(con, "look after") is None
    assert lemma_of(con, "smartphone") is None
    assert lemma_of(con, "") is None


def test_list_words_paging_and_filter(tmp_path):
    con = _con(tmp_path)
    write_kb(con, [], VOCAB, [], {})
    words, total = list_words(con, "A1", page=2, size=1)
    assert total == 2 and [w["word"] for w in words] == ["book"]      # theo thứ hạng: go (30), book (200)
    words, total = list_words(con, None, page=1, size=10)
    assert total == 3 and [w["word"] for w in words] == ["go", "book", "avoid"]
    words, total = list_words(con, "none", page=1, size=10)
    assert total == 0
