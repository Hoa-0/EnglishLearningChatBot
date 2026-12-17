"""Chặng luyện tập và bài viết kiểm tra (giao diện web, 2026-12-17)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import journey
from src.bank.answers import right_answer
from src.bkt.store import get_mastery, load_exercise, save_diagnosis
from src.config import load_criteria, load_edges, load_kcs
from src.db import connect, create_schema, load_graph
from src.planner.metrics import e_p

CRIT = load_criteria()
KCS = [k["code"] for k in load_kcs()]
FIRST = dict(zip(CRIT, [3.5, 3.5, 3.5, 3.5, 2.5, 3.5]))      # grammar < 3
SECOND = dict(zip(CRIT, [3.5, 3.5, 3.5, 3.5, 2.9, 3.5]))
ESSAY = " ".join(["word"] * 160)


def make_db(tmp_path, per_kc=30, only=None):
    c = connect(tmp_path / "t.db")
    create_schema(c)
    load_graph(c, load_kcs(), load_edges())
    rows = [(k, "fix", f"wrong {k} {i}", None, json.dumps(f"Right {k} {i}."), (0.2, 0.5, 0.8)[i % 3],
             json.dumps({"corpus": "test"}))
            for k in KCS for i in range(per_kc if only is None else only.get(k, 0))]
    c.executemany("INSERT INTO exercise(kc,type,prompt,options,answer,difficulty,source) VALUES (?,?,?,?,?,?,?)", rows)
    c.commit()
    return c


@pytest.fixture
def con(tmp_path):
    return make_db(tmp_path)


def do_stage(con, user):
    """Làm hết các bài của chặng đang mở (trả lời đúng)."""
    s = journey.start_stage(con, user)
    while (cur := s.current()) is not None:
        s.submit(right_answer(cur["exercise"]))
        s.next()
    return s


def test_phase_flow(con):
    u = "Lan"
    assert journey.phase(con, u) == "no_essay"
    save_diagnosis(con, u, ESSAY, FIRST, prompt="A")
    assert journey.phase(con, u) == "ready"
    s = journey.start_stage(con, u)
    assert journey.phase(con, u) == "practice"
    s.submit(right_answer(s.current()["exercise"]))
    assert journey.phase(con, u) == "reviewing"
    s.next()
    assert journey.phase(con, u) == "practice"
    while (cur := s.current()) is not None:
        s.submit(right_answer(cur["exercise"]))
        s.next()
    assert s.status == "done" and s.step == s.k
    assert journey.phase(con, u) == "checkpoint_due"
    journey.save_checkpoint(con, u, ESSAY, SECOND, prompt="B")
    assert journey.phase(con, u) == "ready"
    journey.start_stage(con, u)
    st = journey.stages(con, u)
    assert [x["index"] for x in st] == [1, 2] and st[1]["status"] == "active"
    assert st[0]["status"] == "done" and len(st[0]["steps"]) == st[0]["k"]


def test_checkpoint_due_even_while_reviewing_last(con):
    u = "Lan"
    save_diagnosis(con, u, ESSAY, FIRST)
    s = journey.start_stage(con, u)
    while (cur := s.current()) is not None:
        s.submit(right_answer(cur["exercise"]))
    assert s.reviewing and journey.phase(con, u) == "checkpoint_due"


def test_stage_ends_early_when_planner_runs_out(tmp_path):
    # D-Agent quay lại bài cũ khi KC hết bài mới, nên planner chỉ "hết bài" khi KC ứng viên không có bài nào:
    # kho chỉ có bài K12 (cohesion), mục tiêu là grammar -> planner trả None ngay
    con = make_db(tmp_path, only={"K12": 3})
    u = "Lan"
    save_diagnosis(con, u, ESSAY, FIRST)
    s = do_stage(con, u)
    assert s.status == "done" and s.step < s.k
    assert journey.phase(con, u) == "checkpoint_due"


def test_checkpoint_rules(con):
    u = "Lan"
    save_diagnosis(con, u, ESSAY, FIRST, prompt="A")
    s = journey.start_stage(con, u)
    with pytest.raises(ValueError):
        journey.save_checkpoint(con, u, ESSAY, SECOND, prompt="B")
    while (cur := s.current()) is not None:
        s.submit(right_answer(cur["exercise"]))
        s.next()
    before = get_mastery(con, u)
    eid = journey.save_checkpoint(con, u, ESSAY, SECOND, prompt="B")
    assert get_mastery(con, u) == before                              # init=False
    row = con.execute("SELECT round, path_id FROM essay WHERE id = ?", (eid,)).fetchone()
    assert row["round"] == 2 and row["path_id"] == s.path_id
    st = journey.stages(con, u)[0]
    assert st["checkpoint_essay_id"] == eid and st["start_essay_id"] < eid
    prog = journey.stage_progress(con, s.path_id)
    assert prog["before"]["grammar"] == 2.5 and prog["after"]["grammar"] == 2.9
    assert prog["e_p"] == pytest.approx(e_p(FIRST, SECOND, s.goal_criteria))
    with pytest.raises(ValueError):                                   # đã có bài kiểm tra -> không lưu lần nữa
        journey.save_checkpoint(con, u, ESSAY, SECOND, prompt="C")


def test_stage_progress_without_checkpoint(con):
    u = "Lan"
    save_diagnosis(con, u, ESSAY, FIRST)
    s = journey.start_stage(con, u)
    prog = journey.stage_progress(con, s.path_id)
    assert prog["after"] is None and prog["e_p"] is None and prog["before"]["grammar"] == 2.5


def test_next_prompt_prefers_unused(con):
    u = "Lan"
    assert journey.next_prompt(con, u, ["A", "B", "C"]) == "A"
    save_diagnosis(con, u, ESSAY, FIRST, prompt="A")
    assert journey.next_prompt(con, u, ["A", "B", "C"]) == "B"
    save_diagnosis(con, u, ESSAY, FIRST, prompt="B")
    save_diagnosis(con, u, ESSAY, FIRST, prompt="C")
    save_diagnosis(con, u, ESSAY, FIRST, prompt="A")
    assert journey.next_prompt(con, u, ["A", "B", "C"]) == "B"         # dùng hết: đề ít dùng nhất, theo thứ tự


def test_start_stage_refuses_when_not_ready(con):
    u = "Lan"
    with pytest.raises(ValueError):
        journey.start_stage(con, u)                                    # chưa có bài viết
    save_diagnosis(con, u, ESSAY, FIRST)
    journey.start_stage(con, u)
    with pytest.raises(ValueError):
        journey.start_stage(con, u)                                    # đang trong chặng
