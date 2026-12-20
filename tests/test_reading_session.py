"""Nộp bài đọc: BKT theo 4 kỹ năng đọc, kiểm câu trả lời, lịch sử, từ khó, cấp mặc định."""
import json
from datetime import datetime, timedelta

import pytest

from src import clock
from src.bkt.model import bkt_update
from src.config import load_settings
from src.personal.profile import save_level
from src.reading.hard_words import hard_words
from src.reading.session import default_level, history, reading_mastery, submit
from src.reading.store import load_questions, passage
from tests.vocab_helpers import make_vocab_db, reading, word

S = load_settings()
TEXT = "Tom lives near the sea. He walks his dog every day. He works at a bakery in town."


def _db(tmp_path):
    con = make_vocab_db(tmp_path, readings=[reading("r1", "A2", TEXT), reading("r2", "A2", TEXT)])
    p = tmp_path / "q.jsonl"
    rows = []
    for rid in ("r1", "r2"):
        qs = [{"kind": k, "question": f"{rid} {k}?", "options": ["w", "x", "y", "z"], "answer": 1, "evidence": "",
               "passed": True} for k in ("main", "detail", "vocab", "inference")]
        rows.append({"reading_id": rid, "cefr": "A2", "title": rid, "status": "ok", "questions": qs})
    p.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    load_questions(con, p)
    return con


def _answers(con, rid, right=True):
    return {q["id"]: (q["answer"] if right else (q["answer"] + 1) % 4) for q in passage(con, rid)["questions"]}


def test_submit_updates_skill_mastery_bkt(tmp_path):
    con = _db(tmp_path)
    res = submit(con, "u", "r1", _answers(con, "r1"), S)
    init = S["reading"]["init_mastery"]
    assert res["correct"] == 4 and res["n"] == 4
    assert res["mastery"]["R_MAIN"] == {"before": init, "after": pytest.approx(bkt_update(init, True, "mcq4", S["bkt"]))}
    assert reading_mastery(con, "u", init)["R_DETAIL"] > init
    assert reading_mastery(con, "other", init) == {k: init for k in ("R_MAIN", "R_DETAIL", "R_VOCAB", "R_INFER")}
    assert all(r["key"] is not None and "evidence" in r for r in res["results"])


def test_submit_rejects_missing_foreign_or_bad_index_no_rows(tmp_path):
    con = _db(tmp_path)
    a = _answers(con, "r1")
    missing = dict(list(a.items())[:3])
    foreign = {**missing, next(iter(_answers(con, "r2"))): 0}
    bad = {**a, next(iter(a)): 7}
    for ans in (missing, foreign, bad):
        with pytest.raises(ValueError):
            submit(con, "u", "r1", ans, S)
    with pytest.raises(ValueError):
        submit(con, "u", "nope", a, S)
    assert con.execute("SELECT COUNT(*) FROM reading_attempt").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM reading_mastery").fetchone()[0] == 0


def test_resubmit_allowed_new_attempts(tmp_path):
    con = _db(tmp_path)
    submit(con, "u", "r1", _answers(con, "r1"), S)
    submit(con, "u", "r1", _answers(con, "r1", right=False), S)
    assert con.execute("SELECT COUNT(*) FROM reading_attempt").fetchone()[0] == 8


def test_history(tmp_path):
    con = _db(tmp_path)
    d0 = datetime(2026, 12, 20, 9, 0)
    with clock.frozen(d0):
        submit(con, "u", "r1", _answers(con, "r1"), S)
    with clock.frozen(d0 + timedelta(hours=1)):
        submit(con, "u", "r1", _answers(con, "r1", right=False), S)
    h = history(con, "u")
    assert set(h) == {"r1"} and h["r1"]["n"] == 4 and h["r1"]["last_correct"] == 0 and h["r1"]["times"] == 2


def test_hard_words_above_level_ranked_unique(tmp_path):
    con = make_vocab_db(tmp_path, words=[word("sea", 10, "A1"), word("bakery", 900, "B1"), word("abandon", 50, "B2",
                                         forms=["abandon", "abandoned"]), word("consensus", 40, "B2"),
                                         word("dog", 20, "A1")], readings=[])
    text = "The sea. A bakery. They abandoned the dog. Consensus. The bakery again."
    got = hard_words(con, text, "B1", 15)
    assert [w["word"] for w in got] == ["consensus", "abandon", "bakery"]
    assert got[1]["form"] == "abandoned" and got[0]["cefr"] == "B2" and "en" in got[0]["meaning"]
    assert [w["word"] for w in hard_words(con, text, "B1", 1)] == ["consensus"]


def test_default_level_a1_to_a2(tmp_path):
    con = _db(tmp_path)
    assert default_level(con, "u", S) == "A2"
    save_level(con, "u", "writing", "A1", "A1")
    assert default_level(con, "u", S) == "A2"
    save_level(con, "u", "writing", "B1", "B2")
    assert default_level(con, "u", S) == "B1"
