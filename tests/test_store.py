import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.bank.store import check_bank, count_rows, load_exercises, source_name
from src.config import load_edges, load_kcs
from src.db import connect, create_schema, load_graph


def ex(kc, diff, src=None, **kw):
    e = {"kc": kc, "type": "fill", "prompt": "a ___ b", "options": None, "answer": ["x"],
         "difficulty": diff, "cefr": None, "source": src or {"corpus": "wi", "file": "f", "sentence": 1}}
    e.update(kw)
    return e


def full_bank():
    """8 bài mỗi KC, 2 mức độ khó."""
    return [ex(f"K{k}", 0.3 if i % 2 else 0.6) for k in range(1, 13) for i in range(8)]


@pytest.fixture
def con(tmp_path):
    c = connect(tmp_path / "t.db")
    create_schema(c)
    load_graph(c, load_kcs(), load_edges())
    return c


# --- kiểm tra kho ---------------------------------------------------------
def test_check_bank_passes_for_complete_bank():
    assert check_bank(full_bank(), [f"K{k}" for k in range(1, 13)], min_per_kc=8, min_levels=2) == []


def test_check_bank_reports_kc_below_minimum():
    bank = [e for e in full_bank() if not (e["kc"] == "K12" and e["difficulty"] == 0.3)]
    probs = check_bank(bank, [f"K{k}" for k in range(1, 13)], min_per_kc=8, min_levels=2)
    assert any("K12" in p and "4 bài" in p for p in probs)
    assert any("K12" in p and "1 mức" in p for p in probs)


def test_check_bank_reports_missing_answer_difficulty_or_source():
    bank = full_bank() + [ex("K1", None), ex("K1", 0.3, answer=[]), ex("K1", 0.3, source={})]
    probs = check_bank(bank, [f"K{k}" for k in range(1, 13)], min_per_kc=8, min_levels=2)
    assert sum("thiếu" in p for p in probs) == 3


# --- nạp DB ---------------------------------------------------------------
def test_load_exercises_inserts_json_columns_and_replaces_old_rows(con):
    bank = [ex("K3", 0.6, type="choose", options=["a", "b"], answer="b"), ex("K12", 0.5, type="order",
            options=["2", "1"], answer=["1", "2"], src={"book": "bissonnette", "url": "u"})]
    assert load_exercises(con, bank) == 2
    assert load_exercises(con, bank) == 2                     # chạy lại không nhân đôi
    rows = con.execute("SELECT kc, type, options, answer, difficulty, source FROM exercise ORDER BY id").fetchall()
    assert len(rows) == 2
    assert json.loads(rows[0]["options"]) == ["a", "b"] and json.loads(rows[0]["answer"]) == "b"
    assert json.loads(rows[1]["answer"]) == ["1", "2"] and json.loads(rows[1]["source"])["book"] == "bissonnette"


def test_load_exercises_refuses_when_attempts_exist(con):
    load_exercises(con, [ex("K3", 0.6)])
    con.execute("INSERT INTO attempt(user_id, exercise_id, correct) VALUES ('u', 1, 1)")
    con.commit()
    with pytest.raises(RuntimeError, match="attempt"):
        load_exercises(con, [ex("K3", 0.6)])


# --- bảng đếm -------------------------------------------------------------
def test_source_name():
    assert source_name({"corpus": "fce"}) == "fce"
    assert source_name({"book": "bissonnette"}) == "bissonnette"


def test_count_rows_by_kc_source_difficulty():
    bank = [ex("K5", 0.2, src={"book": "bissonnette", "url": "u"})] * 3 + [ex("K5", 0.65, src={"corpus": "fce"})]
    assert count_rows(bank) == [("K5", "bissonnette", 0.2, 3), ("K5", "fce", 0.65, 1)]
