"""Bước chọn bài ưu tiên bài từ lỗi cá nhân của KC planner đã chọn."""
import json

import pytest

from personal_helpers import add_ex, make_db, scores
from src.bkt.store import save_diagnosis
from src.config import load_kcs, load_settings
from src.drill import DrillSession
from src.planner.path import ExerciseBank
from src.planner.session import PathSession

KCS = [k["code"] for k in load_kcs()]
CFG = load_settings()


def _db(tmp_path, name):
    con = make_db(tmp_path, name)
    for k in KCS:
        for i in range(6):
            add_ex(con, k, "fix", (0.2, 0.5, 0.8)[i % 3], prompt=f"wrong {k} {i}", answer=f"Right {k} {i}.")
    save_diagnosis(con, "u", "text " * 160, {**scores(3.5), "grammar": 2.5})
    return con


def _own(con, kc, essay_id=1, edit_index=0, user="u"):
    return add_ex(con, kc, "fix", 0.5, owner=user, prompt=f"own {kc}", answer=f"Own {kc}.",
                  source={"corpus": "own", "essay_id": essay_id, "edit_index": edit_index})


def _first_kc(con):
    return PathSession.start(con, "u", seed=0, bank=ExerciseBank.from_db(con), settings=CFG).current()["kc"]


def test_path_prefers_own_exercise_same_kc(tmp_path):
    base = _db(tmp_path, "a.db")
    kc = _first_kc(base)
    con = _db(tmp_path, "b.db")
    own = _own(con, kc)
    cur = PathSession.start(con, "u", seed=0, bank=ExerciseBank.from_db(con), settings=CFG).current()
    assert cur["kc"] == kc and cur["exercise"]["id"] == own


def test_path_falls_back_to_bank_when_own_done(tmp_path):
    kc = _first_kc(_db(tmp_path, "a.db"))
    con = _db(tmp_path, "b.db")
    own = _own(con, kc)
    con.execute("INSERT INTO attempt(user_id, exercise_id, correct) VALUES ('u', ?, 1)", (own,))
    con.commit()
    cur = PathSession.start(con, "u", seed=0, bank=ExerciseBank.from_db(con), settings=CFG).current()
    assert cur["kc"] == kc and cur["exercise"]["id"] != own


def test_ignored_edit_exercise_not_picked(tmp_path):
    kc = _first_kc(_db(tmp_path, "a.db"))
    con = _db(tmp_path, "b.db")
    eid = con.execute("SELECT id FROM essay").fetchone()[0]
    own = _own(con, kc, essay_id=eid, edit_index=3)
    con.execute("INSERT INTO edit_decision(essay_id, edit_index, decision) VALUES (?, 3, 'ignore')", (eid,))
    con.commit()
    cur = PathSession.start(con, "u", seed=0, bank=ExerciseBank.from_db(con), settings=CFG).current()
    assert cur["exercise"]["id"] != own


def test_other_users_own_never_picked(tmp_path):
    kc = _first_kc(_db(tmp_path, "a.db"))
    con = _db(tmp_path, "b.db")
    other = _own(con, kc, user="v")
    cur = PathSession.start(con, "u", seed=0, bank=ExerciseBank.from_db(con), settings=CFG).current()
    assert cur["exercise"]["id"] != other


def test_drill_prefers_own(tmp_path):
    con = _db(tmp_path, "b.db")
    own = _own(con, "K5")
    d = DrillSession.start(con, "u", "K5", bank=ExerciseBank.from_db(con), settings=CFG)
    assert d.current()["exercise"]["id"] == own
