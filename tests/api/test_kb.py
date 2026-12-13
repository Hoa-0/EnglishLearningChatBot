"""API kho tri thức (/api/kb) và link từ thẻ lỗi, trang kỹ năng."""
import time

import pytest

from src.db import connect
from src.kb.store import write_kb
from tests.api.conftest import h
from tests.api.test_corrections import TEXT, _edit, essay_with


@pytest.fixture(autouse=True)
def _prec(monkeypatch):
    import server.corrections as corr
    monkeypatch.setattr(corr, "kc_precision", lambda settings=None: {"K4": 0.78, "K5": 0.7, "K7": 0.56})


def _card(kc, title, reviewed, keywords=()):
    return {"id": f"grammar:{kc}", "kc": kc, "title": title, "name": title, "cefr": "A1", "criterion": "grammar",
            "rule": f"Quy tắc {kc}", "points": ["ý 1"], "pairs": [{"wrong": "a", "right": "b", "explanation": None}],
            "cause_vi": "nguyên nhân", "keywords_vi": list(keywords), "keywords_en": [], "see_also": ["K13", "K4"],
            "sources": ["nguồn"], "reviewed": reviewed}


def _word(word, rank, forms):
    return {"word": word, "rank": rank, "pos": ["verb"], "cefr": "A2", "cefr_by_pos": [("verb", "A2")],
            "definition_en": f"definition of {word}", "example_en": None, "forms": forms}


CARDS = [_card("K5", "Dùng mạo từ", True, ["mạo từ", "a an the"]), _card("K4", "Chia động từ", False, ["thêm s"]),
         _card("K13", "Số ít số nhiều", True)]
VOCAB = [_word("go", 1, ["go", "went", "gone"]), _word("avoid", 2, ["avoid", "avoided"]),
         _word("school", 3, ["school", "schools"])]
VI = {"go": {"meaning_vi": "đi", "source": "qwen", "reviewed": False},
      "avoid": {"meaning_vi": "tránh", "source": "qwen", "reviewed": True}}


def load(db, cards=CARDS, vocab=VOCAB, vi=VI):
    con = connect(db)
    write_kb(con, cards, vocab, [], vi)
    con.close()


def test_search_returns_urls(client, db):
    load(db)
    hits = client.get("/api/kb/search", params={"q": "mạo từ"}, headers=h()).json()["hits"]
    assert hits[0]["id"] == "grammar:K5" and hits[0]["url"] == "/grammar/K5"
    hits = client.get("/api/kb/search", params={"q": "went"}, headers=h()).json()["hits"]
    assert hits[0]["url"] == "/vocab/go"


def test_search_bad_kind_422(client, db):
    load(db)
    assert client.get("/api/kb/search", params={"q": "go", "kind": "song"}, headers=h()).status_code == 422


def test_search_empty_query_ok(client, db):
    load(db)
    for q in ("", "!!!", "x" * 5000):
        r = client.get("/api/kb/search", params={"q": q}, headers=h())
        assert r.status_code == 200 and isinstance(r.json()["hits"], list)
    assert client.get("/api/kb/search", params={"q": ""}, headers=h()).json()["hits"] == []


def test_kb_empty_db(client):
    assert client.get("/api/kb/grammar", headers=h()).json() == {"cards": []}
    assert client.get("/api/kb/search", params={"q": "go"}, headers=h()).json() == {"hits": []}
    v = client.get("/api/kb/vocab", headers=h()).json()
    assert v["total"] == 0 and v["words"] == []
    assert client.get("/api/kb/vocab/go", headers=h()).status_code == 404


def test_unreviewed_card_hidden(client, db):
    load(db)
    cards = client.get("/api/kb/grammar", headers=h()).json()["cards"]
    assert [c["kc"] for c in cards] == ["K5", "K13"]
    r = client.get("/api/kb/grammar/K4", headers=h())
    assert r.status_code == 404 and r.json()["detail"] == "Thẻ ngữ pháp này chưa sẵn sàng."
    assert client.get("/api/kb/grammar/K99", headers=h()).status_code == 404
    hits = client.get("/api/kb/search", params={"q": "thêm s chia động từ"}, headers=h()).json()["hits"]
    assert "grammar:K4" not in [x["id"] for x in hits]


def test_grammar_card_detail(client, db):
    load(db)
    c = client.get("/api/kb/grammar/K5", headers=h()).json()
    assert c["kc"] == "K5" and c["rule"] == "Quy tắc K5" and c["sources"] == ["nguồn"]
    assert c["see_also"] == [{"kc": "K13", "title": "Số ít số nhiều", "available": True},
                             {"kc": "K4", "title": "Chia động từ", "available": False}]
    assert c["practice_available"] is True and c["source"] and c["license"]


def test_vocab_list_and_filter(client, db):
    load(db)
    v = client.get("/api/kb/vocab", params={"page": 1}, headers=h()).json()
    assert v["total"] == 3 and [w["word"] for w in v["words"]] == ["go", "avoid", "school"]
    assert client.get("/api/kb/vocab", params={"cefr": "Z9"}, headers=h()).status_code == 422
    assert client.get("/api/kb/vocab", params={"cefr": "none"}, headers=h()).json()["total"] == 0


def test_vocab_huge_page_is_empty_not_500(client, db):
    load(db)
    for page in (10**12, 10**30):
        r = client.get("/api/kb/vocab", params={"page": page}, headers=h())
        assert r.status_code == 200 and r.json()["words"] == [] and r.json()["total"] == 3


def test_vocab_entry_label_and_lemma(client, db):
    load(db)
    w = client.get("/api/kb/vocab/went", headers=h()).json()
    assert w["word"] == "go" and w["meaning_vi"] == "đi" and w["meaning_vi_label"] == "do mô hình sinh, chưa kiểm"
    assert w["pos"] == ["verb"] and w["cefr_by_pos"] == [["verb", "A2"]] and w["source"] and w["license"]
    assert client.get("/api/kb/vocab/avoid", headers=h()).json()["meaning_vi_label"] is None
    assert client.get("/api/kb/vocab/school", headers=h()).json()["meaning_vi_label"] is None   # chưa có nghĩa
    r = client.get("/api/kb/vocab/zzz", headers=h())
    assert r.status_code == 404 and r.json()["detail"] == "Không có từ này trong danh sách từ vựng."


def test_index_rebuilt_after_db_change(client, db):
    load(db)
    assert client.get("/api/kb/search", params={"q": "school"}, headers=h()).json()["hits"][0]["id"] == "vocab:school"
    load(db, vocab=VOCAB[:2])
    hits = client.get("/api/kb/search", params={"q": "school"}, headers=h()).json()["hits"]
    assert "vocab:school" not in [x["id"] for x in hits]


def test_essay_edit_links(client, db, con):
    load(db)
    edits = [_edit("school", "avoid", "K7", typ="R:VERB"), _edit("like", "smartphone", "K7", typ="R:NOUN"),
             _edit("it", "look after", "K7", nth_char=TEXT.index("it."), typ="R:VERB"),
             _edit("go", "goes", "K4"), _edit("to", "to the", "K5", typ="M:DET")]
    eid = essay_with(con, edits=edits)
    got = {e["correction"]: e for e in client.get(f"/api/essays/{eid}", headers=h()).json()["corrections"]["edits"]}
    assert got["avoid"]["vocab_word"] == "avoid"
    assert got["smartphone"]["vocab_word"] is None and got["look after"]["vocab_word"] is None
    assert got["goes"]["grammar_card"] is False and got["goes"]["vocab_word"] is None    # K4 chưa kiểm; không phải K7
    assert got["to the"]["grammar_card"] is True


def test_skill_card_has_grammar_flag(client, db):
    load(db)
    client.post("/api/essays", json={"text": " ".join(["word"] * 160), "kind": "first"}, headers=h())
    groups = client.get("/api/skills", headers=h()).json()["groups"]
    skills = {s["code"]: s for g in groups for s in g["skills"]}
    assert skills["K5"]["grammar_card"] is True and skills["K4"]["grammar_card"] is False


def test_search_hit_carries_machine_label(client, db):
    load(db)
    hits = {x["id"]: x for x in client.get("/api/kb/search", params={"q": "đi tránh"}, headers=h()).json()["hits"]}
    assert hits["vocab:go"]["label"] == "do mô hình sinh, chưa kiểm"      # nghĩa Qwen chưa kiểm
    assert hits["vocab:avoid"]["label"] is None                            # đã kiểm


def test_cold_index_built_once_under_concurrency(client, db, monkeypatch):
    import threading

    import server.deps as deps
    load(db)
    calls, real = [], deps.build_index

    def slow_build(con, settings, include_unreviewed=False):
        calls.append(1)
        time.sleep(0.3)
        return real(con, settings, include_unreviewed)
    monkeypatch.setattr(deps, "build_index", slow_build)
    deps._KB_INDEX.clear()
    threads = [threading.Thread(target=lambda: client.get("/api/kb/search", params={"q": "go"}, headers=h()))
               for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == 1
