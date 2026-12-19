"""Luyện thêm theo kỹ năng: lượt 5 bài của một KC, cập nhật mastery, không đụng chặng đang học."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import journey
from src.bkt.store import get_mastery, save_diagnosis
from src.config import load_criteria, load_edges, load_kcs, load_settings
from src.db import connect, create_schema, load_graph
from src.drill import DrillSession
from src.planner.path import ExerciseBank
from src.planner.session import PathSession

CRIT = load_criteria()
KCS = [k["code"] for k in load_kcs()]
CFG = load_settings()
SCORES = dict(zip(CRIT, [3.5, 3.5, 3.5, 3.5, 2.5, 3.5]))


@pytest.fixture
def con(tmp_path):
    c = connect(tmp_path / "t.db")
    create_schema(c)
    load_graph(c, load_kcs(), load_edges())
    c.executemany("INSERT INTO exercise(kc,type,prompt,options,answer,difficulty,source) VALUES (?,?,?,?,?,?,?)",
                  [(k, "fix", f"wrong {k} {i}", None, json.dumps(f"Right {k} {i}."), (0.2, 0.5, 0.8)[i % 3],
                    json.dumps({"corpus": "test"})) for k in KCS if k != "K12" for i in range(12)])
    c.commit()
    save_diagnosis(c, "Lan", "text " * 160, SCORES, prompt="p")
    return c


def bank(con):
    return ExerciseBank.from_db(con)


def key(con, ex_id):
    return json.loads(con.execute("SELECT answer FROM exercise WHERE id = ?", (ex_id,)).fetchone()[0])


def test_start_picks_exercises_of_the_kc(con):
    d = DrillSession.start(con, "Lan", "K5", bank(con), CFG)
    cur = d.current()
    assert cur["kc"] == "K5" and cur["exercise"]["kc"] == "K5" and cur["step"] == 1 and d.k == 5


def test_start_returns_open_drill_even_for_other_kc(con):
    d1 = DrillSession.start(con, "Lan", "K5", bank(con), CFG)
    d2 = DrillSession.start(con, "Lan", "K3", bank(con), CFG)
    assert d2.id == d1.id and d2.kc == "K5"
    assert con.execute("SELECT COUNT(*) FROM drill").fetchone()[0] == 1


def test_kc_without_exercises_raises(con):
    with pytest.raises(ValueError, match="chưa có bài"):
        DrillSession.start(con, "Lan", "K12", bank(con), CFG)


def test_user_without_diagnosis_raises(con):
    with pytest.raises(ValueError):
        DrillSession.start(con, "Minh", "K5", bank(con), CFG)


def test_submit_updates_mastery_and_records_drill_id(con):
    d = DrillSession.start(con, "Lan", "K5", bank(con), CFG)
    before = get_mastery(con, "Lan")["K5"]
    ex_id = d.current()["exercise"]["id"]
    fb = d.submit(key(con, ex_id))
    assert fb["correct"] and fb["after"] > before and get_mastery(con, "Lan")["K5"] == fb["after"]
    row = con.execute("SELECT drill_id, path_id, step FROM attempt").fetchone()
    assert tuple(row) == (d.id, None, 1)
    assert d.reviewing


def test_drill_does_not_change_journey_phase_mid_stage(con):
    PathSession.start(con, "Lan", bank=bank(con), settings=CFG)
    assert journey.phase(con, "Lan") == "practice"
    d = DrillSession.start(con, "Lan", "K7", bank(con), CFG)
    d.submit("x")
    assert journey.phase(con, "Lan") == "practice"
    s = PathSession.load(con, "Lan", settings=CFG)
    assert s.step == 0 and s.history() == []


def test_drill_finishes_after_length_and_never_repeats(con):
    d = DrillSession.start(con, "Lan", "K5", bank(con), CFG)
    seen = []
    for _ in range(5):
        cur = d.current()
        seen.append(cur["exercise"]["id"])
        d.submit("wrong")
        d.next()
    assert d.status == "done" and d.current() is None and len(set(seen)) == 5
    s = d.summary()
    assert s["n"] == 5 and s["correct"] == 0 and s["kc"] == "K5"
    with pytest.raises(RuntimeError):
        d.submit("x")


def test_load_survives_reload_with_same_pending(con):
    d = DrillSession.start(con, "Lan", "K5", bank(con), CFG)
    d.hint()
    again = DrillSession.load(con, "Lan", bank(con), CFG)
    assert again.current()["exercise"]["id"] == d.current()["exercise"]["id"] and again.hinted


def test_new_drill_after_done(con):
    d = DrillSession.start(con, "Lan", "K5", bank(con), CFG)
    for _ in range(5):
        d.submit("x")
    d2 = DrillSession.start(con, "Lan", "K3", bank(con), CFG)
    assert d2.id != d.id and d2.kc == "K3" and d2.status == "active"


def test_purge_removes_drills(con):
    from scripts.purge_users import purge
    d = DrillSession.start(con, "Lan", "K5", bank(con), CFG)
    d.submit("x")
    n = purge(con, ["Lan"])
    assert n["drill"] == 1 and con.execute("SELECT COUNT(*) FROM drill").fetchone()[0] == 0


def test_drill_never_picks_pending_stage_exercise_and_vice_versa(con):
    s = PathSession.start(con, "Lan", bank=bank(con), settings=CFG)
    stage_ex, stage_kc = s.pending[0], s.pending[1]
    for _ in range(4):                                     # mọi bài của KC đó trừ bài đang chờ
        d = DrillSession.start(con, "Lan", stage_kc, bank(con), CFG)
        while d.status == "active":
            assert d.pending != stage_ex
            d.submit("x")
    d = DrillSession.start(con, "Lan", "K5", bank(con), CFG)
    s2 = PathSession.load(con, "Lan", bank=bank(con), settings=CFG)
    s2.submit("x")
    assert s2.pending[0] != d.pending


def test_start_reports_resumed_drill(con):
    d1 = DrillSession.start(con, "Lan", "K5", bank(con), CFG)
    assert not d1.resumed
    assert DrillSession.start(con, "Lan", "K3", bank(con), CFG).resumed


def _mcq_k12(con):
    """K12 chỉ có 2 bài trắc nghiệm: bài mơ hồ (2 phương án đúng) ở đúng độ khó = mastery, bài thường ở xa."""
    m = get_mastery(con, "Lan")["K12"]
    con.executemany("INSERT INTO exercise(kc,type,prompt,options,answer,difficulty,source) VALUES (?,?,?,?,?,?,?)",
                    [("K12", "mcq4", "ambiguous", json.dumps(["x", "y", "X", "z"]), json.dumps("x"), m, "{}"),
                     ("K12", "mcq4", "clear", json.dumps(["x", "y", "w", "z"]), json.dumps("y"),
                      0.0 if m > 0.5 else 1.0, "{}")])
    con.commit()


def test_drill_excludes_ambiguous_when_flag(con):
    _mcq_k12(con)
    d = DrillSession.start(con, "Lan", "K12", exclude_ambiguous=True)
    assert d.current()["exercise"]["prompt"] == "clear"
    assert con.execute("SELECT exclude_ambiguous FROM drill WHERE id = ?", (d.id,)).fetchone()[0] == 1


def test_drill_default_unchanged(con):
    _mcq_k12(con)
    d = DrillSession.start(con, "Lan", "K12")
    assert con.execute("SELECT exclude_ambiguous FROM drill WHERE id = ?", (d.id,)).fetchone()[0] == 0
    assert d.current()["exercise"]["prompt"] == "ambiguous"
