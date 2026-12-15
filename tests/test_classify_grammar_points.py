"""Phân loại toàn kho vào điểm ngữ pháp, mẫu kiểm tay, nối vào nạp kho."""
import importlib.util
import json
from pathlib import Path

from src.bank.store import load_exercises
from tests.personal_helpers import add_ex, make_db

ROOT = Path(__file__).resolve().parents[1]


def _mod(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


cgp = _mod("classify_grammar_points")


def _bank(con):
    ids = {}
    ids["the"] = add_ex(con, "K5", "fix", prompt="The money is not the most important thing in life.",
                        answer="Money is not the most important thing in life.", source={"corpus": "wi", "errant": "U:DET"})
    ids["an"] = add_ex(con, "K5", "fix", prompt="My father is engineer at a big company.",
                       answer="My father is an engineer at a big company.", source={"corpus": "wi", "errant": "M:DET"})
    ids["sva"] = add_ex(con, "K4", "fix", prompt="There is many students in the library today.",
                        answer="There are many students in the library today.", source={"corpus": "wi", "errant": "R:VERB:SVA"})
    ids["k14"] = add_ex(con, "K14", "fix", prompt="Please turn of the lights.", answer="Please turn off the lights.",
                        source={"corpus": "wi", "errant": "R:PART"})
    ids["other"] = add_ex(con, "K10", "fill", prompt="She ___ here.", answer=["lives"], source={"section": "x"})
    ids["k2"] = add_ex(con, "K2", "fix", prompt="i like it", answer="I like it.", source={"errant": "R:ORTH"})
    ids["own"] = add_ex(con, "K5", "fix", owner="u", prompt="I saw cat in the garden yesterday.",
                        answer="I saw a cat in the garden yesterday.", source={"essay_id": 1, "edit_index": 0})
    return ids


def test_classify_all_writes_rows_and_coverage(tmp_path):
    con = make_db(tmp_path)
    ids = _bank(con)
    cov = cgp.classify_all(con)
    got = dict(con.execute("SELECT exercise_id, point FROM exercise_point").fetchall())
    assert got[ids["the"]] == "art_the" and got[ids["an"]] == "art_a_an" and got[ids["sva"]] == "sva_be"
    assert got[ids["other"]] == "K10_other" and ids["k2"] not in got and ids["own"] not in got
    assert cov["K5"] == (2, 2) and cov["K10"] == (0, 1)
    cgp.classify_all(con)
    assert con.execute("SELECT COUNT(*) FROM exercise_point").fetchone()[0] == len(got)


def test_sample_only_specific_points_deterministic(tmp_path):
    con = make_db(tmp_path)
    _bank(con)
    cgp.classify_all(con)
    a, b = cgp.sample(con, 3, 7), cgp.sample(con, 3, 7)
    assert a == b and len(a) == 3
    assert all(not r["point"].endswith("_other") and r["valid"] == "" and r["right"] for r in a)


def test_summarize_ignores_blank(tmp_path):
    con = make_db(tmp_path)
    _bank(con)
    cgp.classify_all(con)
    rows = cgp.sample(con, 4, 7)
    rows[0]["valid"], rows[1]["valid"] = "1", "0"
    p = tmp_path / "s.csv"
    cgp.write_csv(rows, p)
    s = cgp.summarize(p)
    assert s["n"] == 2 and s["valid"] == 1 and s["rate"] == 0.5


def test_reload_bank_with_points_does_not_break_fk(tmp_path):
    con = make_db(tmp_path)
    ids = _bank(con)
    con.execute("DELETE FROM exercise WHERE id = ?", (ids["own"],))
    con.commit()
    cgp.classify_all(con)
    item = {"kc": "K5", "type": "fix", "prompt": "a", "answer": "b", "difficulty": 0.5, "source": {"corpus": "t"}}
    assert load_exercises(con, [item]) == 1
    assert con.execute("SELECT COUNT(*) FROM exercise_point").fetchone()[0] == 0


def test_load_bank_calls_classify(tmp_path, monkeypatch):
    lb = _mod("load_bank")
    db = tmp_path / "app.db"
    make_db(tmp_path, "app.db").close()
    item = {"kc": "K5", "type": "fix", "prompt": "The money is good for us all.", "answer": "Money is good for us all.",
            "difficulty": 0.5, "source": {"corpus": "wi", "errant": "U:DET"}}
    calls = []
    monkeypatch.setattr(lb, "read_jsonl", lambda p: [item])
    monkeypatch.setattr(lb, "db_path", lambda: db)
    monkeypatch.setattr(lb, "COUNTS", tmp_path / "counts.csv")
    monkeypatch.setattr(lb, "classify_all", lambda con, **k: calls.append(1) or {"K5": (1, 1)})
    lb.main()
    assert calls == [1]


def test_sample_is_random_not_per_point(tmp_path):
    con = make_db(tmp_path)
    for i in range(90):
        eid = add_ex(con, "K5", "fix", prompt=f"The cash {i} is good.", answer=f"Cash {i} is good.")
        con.execute("INSERT INTO exercise_point VALUES (?, 'K5', 'art_the')", (eid,))
    for i in range(10):
        eid = add_ex(con, "K4", "fix", prompt=f"There is {i} cats.", answer=f"There are {i} cats.")
        con.execute("INSERT INTO exercise_point VALUES (?, 'K4', 'sva_be')", (eid,))
    con.commit()
    rows = cgp.sample(con, 20, 7)
    assert sum(r["point"] == "art_the" for r in rows) >= 14            # theo tỉ lệ kho (90%), không chia đều
