"""Nạp câu hỏi đọc hiểu từ JSONL vào DB."""
import json

from src.config import load_settings
from src.reading.store import load_questions, passage, passages, read_jsonl
from tests.vocab_helpers import make_vocab_db, reading

CFG = load_settings()["reading"]
TEXT = "Tom lives near the sea. He walks his dog every day. He works at a bakery in town."


def _q(kind, passed=True, answer=1):
    return {"kind": kind, "question": f"Q {kind}?", "options": ["w", "x", "y", "z"], "answer": answer,
            "evidence": "He walks his dog every day.", "passed": passed}


def _row(rid, cefr="A2", n_ok=5, status="ok"):
    qs = [_q(k, passed=i < n_ok) for i, k in enumerate(["main", "detail", "detail", "vocab", "inference"])]
    return {"reading_id": rid, "cefr": cefr, "title": rid, "status": status, "questions": qs if status == "ok" else []}


def _db(tmp_path):
    return make_vocab_db(tmp_path, readings=[reading("r1", "A2", TEXT), reading("r2", "B1", TEXT),
                                             reading("r3", "B2", TEXT)])


def _write(path, rows, extra=""):
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n" + extra, encoding="utf-8")


def test_load_only_passed_and_known_readings(tmp_path):
    con = _db(tmp_path)
    p = tmp_path / "q.jsonl"
    _write(p, [_row("r1"), _row("r2", "B1", n_ok=2), _row("gone"), _row("r3", "B2", status="invalid")])
    res = load_questions(con, p)
    assert res["questions"] == 7 and res["passages"] == 2
    assert con.execute("SELECT COUNT(*) FROM reading_question WHERE reading_id = 'gone'").fetchone()[0] == 0
    assert con.execute("SELECT text FROM reading_text WHERE reading_id = 'r1'").fetchone()[0] == TEXT


def test_options_kept_in_file_order(tmp_path):
    con = _db(tmp_path)
    p = tmp_path / "q.jsonl"
    _write(p, [_row("r1")])
    load_questions(con, p)
    rows = con.execute("SELECT options, answer FROM reading_question ORDER BY position").fetchall()
    assert all(json.loads(o) == ["w", "x", "y", "z"] and a == 1 for o, a in rows)   # đã trộn lúc sinh


def test_bad_and_duplicate_lines(tmp_path):
    p = tmp_path / "q.jsonl"
    _write(p, [_row("r1", n_ok=1), _row("r1", n_ok=5)], extra='{"reading_id": "r2", "stat')
    rows = read_jsonl(p)
    assert set(rows) == {"r1"} and sum(q["passed"] for q in rows["r1"]["questions"]) == 5


def test_passages_min_questions(tmp_path):
    con = _db(tmp_path)
    p = tmp_path / "q.jsonl"
    _write(p, [_row("r1"), _row("r2", "B1", n_ok=2)])
    load_questions(con, p)
    assert [x["id"] for x in passages(con, "A2", CFG["min_questions"])] == ["r1"]
    assert passages(con, "B1", CFG["min_questions"]) == []
    d = passage(con, "r1")
    assert d["text"] == TEXT and len(d["questions"]) == 5 and d["questions"][0]["position"] == 0
    assert passage(con, "nope") is None


def test_reload_replaces(tmp_path):
    con = _db(tmp_path)
    p = tmp_path / "q.jsonl"
    _write(p, [_row("r1")])
    load_questions(con, p)
    _write(p, [_row("r2", "B1")])
    load_questions(con, p)
    assert {r[0] for r in con.execute("SELECT DISTINCT reading_id FROM reading_question")} == {"r2"}


def test_build_kb_loads_questions(tmp_path, monkeypatch):
    import scripts.build_kb as bk
    from src import config
    from src.db import connect
    from tests.vocab_helpers import WORDS
    make_vocab_db(tmp_path, [], []).close()
    p = tmp_path / "q.jsonl"
    _write(p, [_row("r1")])
    real = config.load_settings()
    monkeypatch.setattr(bk, "load_cards_from_config", lambda: [])
    monkeypatch.setattr(bk, "load_ngsl", lambda *a: [dict(w) for w in WORDS])
    monkeypatch.setattr(bk, "attach_levels", lambda *a: None)
    monkeypatch.setattr(bk, "load_cefr_levels", lambda *a: {})
    monkeypatch.setattr(bk, "load_onestop", lambda *a: [reading("r1", "A2", TEXT)])
    monkeypatch.setattr(bk, "read_vi_csv", lambda *a: {})
    monkeypatch.setattr(bk.config, "load_settings", lambda: {**real, "reading": {**real["reading"], "questions_file": str(p)}})
    assert bk.main(["--db", str(tmp_path / "v.db")]) == 0
    assert connect(tmp_path / "v.db").execute("SELECT COUNT(*) FROM reading_question").fetchone()[0] == 5
