"""Cá nhân hóa: lược đồ mới, đồng hồ giả, kho không lẫn bài cá nhân."""
import json
from datetime import date, datetime

import pytest

from src.config import load_edges, load_kcs
from src.db import connect, create_schema, load_graph

NEW_TABLES = {"learner_profile", "error_log", "review_box", "mastery_history", "quiz"}


def _db(tmp_path, name="t.db"):
    con = connect(tmp_path / name)
    create_schema(con)
    load_graph(con, load_kcs(), load_edges())
    return con


def _cols(con, table):
    return {r[1] for r in con.execute(f"PRAGMA table_info({table})")}


def _ex(con, kc="K4", owner=None):
    cur = con.execute("INSERT INTO exercise(kc, type, prompt, options, answer, difficulty, cefr, source, owner_user_id) "
                      "VALUES (?, 'fix', 'She go.', NULL, ?, 0.5, NULL, '{}', ?)", (kc, json.dumps("She goes."), owner))
    con.commit()
    return cur.lastrowid


def test_new_tables_and_columns(tmp_path):
    con = _db(tmp_path)
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert NEW_TABLES <= tables
    assert "owner_user_id" in _cols(con, "exercise") and "kind" in _cols(con, "attempt")


def test_migrate_old_db_adds_columns(tmp_path):
    con = connect(tmp_path / "old.db")
    con.execute("CREATE TABLE exercise (id INTEGER PRIMARY KEY AUTOINCREMENT, kc TEXT NOT NULL, type TEXT NOT NULL, "
                "prompt TEXT NOT NULL, options TEXT, answer TEXT NOT NULL, difficulty REAL NOT NULL, cefr TEXT, "
                "source TEXT NOT NULL)")
    con.execute("CREATE TABLE attempt (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, "
                "exercise_id INTEGER NOT NULL, correct INTEGER NOT NULL, "
                "created_at TEXT NOT NULL DEFAULT (datetime('now')))")
    con.commit()
    create_schema(con)
    create_schema(con)                                   # chạy lại không lỗi
    assert "owner_user_id" in _cols(con, "exercise") and "kind" in _cols(con, "attempt")
    idx = {r[1] for r in con.execute("PRAGMA index_list(exercise)")}
    assert "idx_exercise_owner" in idx


def test_bank_excludes_owned_exercises(tmp_path):
    from src.planner.path import ExerciseBank
    con = _db(tmp_path)
    bank_id, own_id = _ex(con), _ex(con, owner="u")
    ids = {e["id"] for e in ExerciseBank.from_db(con).candidates("K4")}
    assert bank_id in ids and own_id not in ids


def test_load_exercises_refuses_with_owned(tmp_path):
    from src.bank.store import load_exercises
    con = _db(tmp_path)
    _ex(con, owner="u")
    with pytest.raises(RuntimeError, match="bài tập cá nhân"):
        load_exercises(con, [])


def test_clock_frozen():
    from src import clock
    with clock.frozen(datetime(2026, 1, 2, 3, 4, 5)):
        assert clock.now() == "2026-01-02 03:04:05"
        assert clock.today() == date(2026, 1, 2)
    assert clock.now() != "2026-01-02 03:04:05"


def test_personal_settings():
    from src.config import load_settings
    p = load_settings()["personal"]
    assert p["placement"]["items"] == 16 and p["placement"]["step"] == 0.15
    assert p["placement"]["cefr_bands"] == [[0.45, "A2", "A2"], [0.725, "B1", "B2"], [1.01, "C1", "C2"]]
    assert p["own_errors"]["min_precision"] == 0.5
    assert p["review"] == {"intervals_days": [1, 3, 7, 14, 30], "max_kcs": 4, "items_per_kc": 2}
