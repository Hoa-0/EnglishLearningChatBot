import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.bkt.store import get_mastery, save_diagnosis, submit_attempt
from src.config import load_criteria, load_edges, load_kcs
from src.db import connect, create_schema, load_graph

CRIT = load_criteria()


@pytest.fixture
def con(tmp_path):
    c = connect(tmp_path / "t.db")
    create_schema(c)
    load_graph(c, load_kcs(), load_edges())
    c.executemany("INSERT INTO exercise(kc,type,prompt,options,answer,difficulty,source) VALUES (?,?,?,?,?,?,?)", [
        ("K3", "fix", "He go home.", None, json.dumps("He goes home."), 0.3, json.dumps({"corpus": "wi"})),
        ("K3", "choose", "Chọn câu viết đúng.", json.dumps(["He go home.", "He goes home."]),
         json.dumps("He goes home."), 0.3, json.dumps({"corpus": "wi"})),
    ])
    c.commit()
    return c


def _diagnose(con, user="u1", level=3.0):
    scores = {c: level for c in CRIT}
    return save_diagnosis(con, user, "My essay text " * 20, scores, prompt="Đề 1")


# --- chẩn đoán ------------------------------------------------------------
def test_save_diagnosis_writes_essay_and_mastery_for_every_kc(con):
    scores = dict(zip(CRIT, [1.5, 2.0, 2.5, 3.0, 3.5, 4.0]))
    essay_id, m = save_diagnosis(con, "u1", "word " * 160, scores, prompt="Đề 1")
    row = con.execute("SELECT * FROM essay WHERE id = ?", (essay_id,)).fetchone()
    assert row["user_id"] == "u1" and row["round"] == 1 and row["word_count"] == 160
    assert [row[c] for c in CRIT] == pytest.approx([1.5, 2.0, 2.5, 3.0, 3.5, 4.0])
    assert get_mastery(con, "u1") == pytest.approx(m)
    assert len(m) == len(load_kcs()) == 14 and m["K3"] == pytest.approx((3.5 - 1) / 4)       # K3 thuộc grammar


def test_second_essay_is_round_2_and_does_not_reset_mastery(con):
    _diagnose(con)
    submit_attempt(con, "u1", 1, "He goes home.")
    before = get_mastery(con, "u1")
    eid, _ = save_diagnosis(con, "u1", "x " * 160, {c: 4.0 for c in CRIT}, round_=2, init=False)
    assert con.execute("SELECT round FROM essay WHERE id = ?", (eid,)).fetchone()[0] == 2
    assert get_mastery(con, "u1") == before


# --- nộp bài ----------------------------------------------------------------
def test_correct_attempt_raises_mastery_and_logs_before_after(con):
    _diagnose(con)
    m0 = get_mastery(con, "u1")["K3"]
    r = submit_attempt(con, "u1", 1, "He goes home.", agent="P", path_id="p1", step=1)
    assert r["correct"] is True and r["before"] == pytest.approx(m0) and r["after"] > m0
    row = con.execute("SELECT * FROM attempt").fetchone()
    assert (row["user_id"], row["exercise_id"], row["correct"], row["agent"], row["step"]) == ("u1", 1, 1, "P", 1)
    assert row["mastery_before"] == pytest.approx(m0) and row["mastery_after"] == pytest.approx(r["after"])
    assert json.loads(row["answer"]) == "He goes home."
    assert get_mastery(con, "u1")["K3"] == pytest.approx(r["after"])


def test_wrong_attempt_lowers_mastery(con):
    _diagnose(con)
    m0 = get_mastery(con, "u1")["K3"]
    r = submit_attempt(con, "u1", 1, "He go home.")
    assert r["correct"] is False and r["after"] < m0
    assert get_mastery(con, "u1")["K3"] == pytest.approx(r["after"])


def test_choose_by_option_index_and_smaller_change_than_fix(con):
    _diagnose(con, user="a")
    _diagnose(con, user="b")
    ra = submit_attempt(con, "a", 2, 1)              # chọn phương án số 1 (đúng)
    rb = submit_attempt(con, "b", 1, "He goes home.")
    assert ra["correct"] and rb["correct"]
    assert ra["after"] - ra["before"] < rb["after"] - rb["before"]


def test_only_the_exercise_kc_changes(con):
    _diagnose(con)
    before = get_mastery(con, "u1")
    submit_attempt(con, "u1", 1, "He goes home.")
    after = get_mastery(con, "u1")
    assert {k for k in before if before[k] != after[k]} == {"K3"}


def test_failed_write_leaves_db_unchanged(con):
    _diagnose(con)
    before = get_mastery(con, "u1")
    with pytest.raises(Exception):
        submit_attempt(con, "u1", 1, "He goes home.", agent="not-an-agent")   # vi phạm CHECK của attempt
    assert get_mastery(con, "u1") == before
    assert con.execute("SELECT COUNT(*) FROM attempt").fetchone()[0] == 0


def test_attempt_without_diagnosis_raises(con):
    with pytest.raises(ValueError, match="chẩn đoán"):
        submit_attempt(con, "nobody", 1, "He goes home.")


def test_unknown_exercise_raises(con):
    _diagnose(con)
    with pytest.raises(ValueError, match="999"):
        submit_attempt(con, "u1", 999, "x")
