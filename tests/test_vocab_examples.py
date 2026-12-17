"""Câu ví dụ cho bài điền từ lấy từ bài đọc cùng cấp."""
from src.config import load_settings
from src.kb.store import write_kb
from src.vocab.examples import (build_examples, definition_pos, examples_for, find_examples, pos_matches,
                                 split_sentences)
from tests.vocab_helpers import make_vocab_db, reading, word

CFG = load_settings()["vocab"]
PAD = "on a quiet morning in the small town"            # 8 từ đệm cho đủ độ dài


def _w(w, cefr="A2", forms=None):
    return {"word": w, "cefr": cefr, "forms": forms or [w, w + "s"]}


def _r(id_, cefr, text):
    return {"id": id_, "cefr": cefr, "text": text}


def test_split_sentences():
    got = split_sentences("He came home. Was it late?\nShe said “yes!” Then we left.")
    assert got == ["He came home.", "Was it late?", "She said “yes!”", "Then we left."]


def test_match_form_case_insensitive():
    text = f"Accidents happen {PAD} every day."
    rows = find_examples([_w("accident")], [_r("r1", "A2", text)], {**CFG, "example_base_form": False})
    assert len(rows) == 1
    r = rows[0]
    assert r["form"] == "Accidents" and r["char_start"] == 0 and r["reading_id"] == "r1" and r["cefr"] == "A2"


def test_skip_proper_noun():
    rows = find_examples([_w("rose")], [_r("r1", "A2", f"We met Rose {PAD} near the station.")], CFG)
    assert rows == []


def test_skip_repeated_form():
    rows = find_examples([_w("car")], [_r("r1", "A2", f"The car {PAD} hit another car.")], CFG)
    assert rows == []


def test_length_bounds():
    short = "The car was red."
    long_ = "The car " + " ".join(["very"] * 28) + " fast."
    assert find_examples([_w("car")], [_r("r1", "A2", f"{short} {long_}")], CFG) == []


def test_prefers_same_level_then_adjacent():
    b1 = _r("rb1", "B1", f"Her advice helped me {PAD}.")
    a2 = _r("ra2", "A2", f"His advice was good {PAD}.")
    rows = find_examples([_w("advice", "B1")], [a2, b1], {**CFG, "examples_per_word": 1})
    assert [r["reading_id"] for r in rows] == ["rb1"]
    rows = find_examples([_w("advice", "B1")], [a2], CFG)
    assert [r["reading_id"] for r in rows] == ["ra2"]


def test_keeps_shortest_three():
    sents = [f"The car {PAD}" + " now" * i + "." for i in range(5)]
    rows = find_examples([_w("car")], [_r("r1", "A2", " ".join(reversed(sents)))], CFG)
    assert [r["sentence"] for r in rows] == sents[:3]


def test_build_examples_replaces_rows(tmp_path):
    con = make_vocab_db(tmp_path)
    cov = build_examples(con, load_settings())
    n = con.execute("SELECT COUNT(*) FROM vocab_example").fetchone()[0]
    assert n > 0 and cov["A2"][0] >= 5
    build_examples(con, load_settings())
    assert con.execute("SELECT COUNT(*) FROM vocab_example").fetchone()[0] == n
    assert examples_for(con, "car")[0]["form"] == "car"
    write_kb(con, [], [word("car", 1, "A2")], [reading("reading:new", "A2", f"My car is blue {PAD}.")], {})
    build_examples(con, load_settings())
    ids = {r[0] for r in con.execute("SELECT reading_id FROM vocab_example")}
    assert ids == {"reading:new"}


def test_build_kb_rebuilds_examples(tmp_path, monkeypatch):
    import scripts.build_kb as bk
    from src.db import connect
    from tests.vocab_helpers import READINGS, WORDS
    con = make_vocab_db(tmp_path, [], [])
    con.close()
    monkeypatch.setattr(bk, "load_cards_from_config", lambda: [])
    monkeypatch.setattr(bk, "load_ngsl", lambda *a: [dict(w) for w in WORDS])
    monkeypatch.setattr(bk, "attach_levels", lambda *a: None)
    monkeypatch.setattr(bk, "load_cefr_levels", lambda *a: {})
    monkeypatch.setattr(bk, "load_onestop", lambda *a: READINGS)
    monkeypatch.setattr(bk, "read_vi_csv", lambda *a: {})
    assert bk.main(["--db", str(tmp_path / "v.db")]) == 0
    con = connect(tmp_path / "v.db")
    assert con.execute("SELECT COUNT(*) FROM vocab_example").fetchone()[0] > 0


def test_base_form_only():
    text = f"Accidents happen {PAD} every day. An accident happened {PAD} today."
    rows = find_examples([_w("accident")], [_r("r1", "A2", text)], CFG)
    assert [r["form"] for r in rows] == ["accident"]


def test_definition_pos_and_match():
    assert definition_pos("to disagree; to protest", ["noun", "verb"]) == "VERB"
    assert definition_pos("the time that existed before now", ["adjective", "preposition"]) == "NOUN"
    assert definition_pos("control of money", ["noun", "verb"]) == "NOTVERB"
    assert definition_pos("large", ["adjective"]) is None and definition_pos("", ["noun"]) is None
    assert pos_matches("VERB", "VERB") and not pos_matches("VERB", "NOUN")
    assert pos_matches("NOTVERB", "NOUN") and not pos_matches("NOTVERB", "AUX") and pos_matches(None, "X")


def test_pos_check_skips_other_sense():
    w = {**_w("object", "B1", ["object", "objects"]), "pos": ["noun", "verb"], "definition": "to disagree; to protest"}
    text = f"The heat sink must be cooler than the object {PAD}. Some relatives may object to the plan {PAD}."
    rows = find_examples([w], [_r("r1", "B1", text)], CFG)
    assert [r["sentence"].startswith("Some relatives") for r in rows] == [True]
