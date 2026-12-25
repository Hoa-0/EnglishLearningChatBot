import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.bank.answers import right_answer, wrong_answer
from src.bkt.store import get_mastery, save_diagnosis
from src.config import load_criteria, load_edges, load_kcs
from src.db import connect, create_schema, load_graph
from src.planner.metrics import e_p
from src.planner.session import PathSession


@pytest.fixture(autouse=True)
def _rule_planner(monkeypatch):
    """Các test ở đây kiểm KnowLP LUẬT (dừng ở θ, S-Agent): ghim planner.policy = knowlp dù mặc định là knowlp_g."""
    import src.planner.session as sess
    from src.config import load_settings as real
    def pinned():
        cfg = real()
        return dict(cfg, planner=dict(cfg["planner"], policy="knowlp"))
    monkeypatch.setattr(sess, "load_settings", pinned)


CRIT = load_criteria()
KCS = [k["code"] for k in load_kcs()]
GRAMMAR_LOW = dict(zip(CRIT, [3.5, 3.5, 3.5, 3.5, 2.5, 3.5]))


@pytest.fixture
def con(tmp_path):
    c = connect(tmp_path / "t.db")
    create_schema(c)
    load_graph(c, load_kcs(), load_edges())
    rows = [(k, "fix", f"wrong {k} {i}", None, json.dumps(f"Right {k} {i}."), (0.2, 0.5, 0.8)[i % 3],
             json.dumps({"corpus": "test"})) for k in KCS for i in range(30)]
    c.executemany("INSERT INTO exercise(kc,type,prompt,options,answer,difficulty,source) VALUES (?,?,?,?,?,?,?)", rows)
    c.commit()
    return c


def user(con, name="u", scores=GRAMMAR_LOW, **override):
    save_diagnosis(con, name, "essay " * 160, scores)
    for k, p in override.items():
        con.execute("UPDATE mastery SET p = ? WHERE user_id = ? AND kc = ?", (p, name, k))
    con.commit()
    return name


# --- bắt đầu và nộp bài ----------------------------------------------------------
def test_start_creates_active_path_with_pending_exercise(con):
    s = PathSession.start(con, user(con), seed=0)
    cur = s.current()
    assert s.status == "active" and s.step == 0
    assert cur["exercise"]["kc"] == cur["kc"] and cur["agent"] == "P" and cur["step"] == 1
    assert "answer" in cur["exercise"] and cur["exercise"]["prompt"]
    assert s.goal_criteria == ["grammar"] and set(s.state.goals) == {"K3", "K4", "K5", "K13"}


def test_submit_grades_updates_mastery_and_moves_on(con):
    s = PathSession.start(con, user(con), seed=0)
    first = s.current()
    fb = s.submit(right_answer(first["exercise"]))
    assert fb["correct"] and fb["after"] > fb["before"] and fb["kc"] == first["kc"]
    assert fb["key"] == first["exercise"]["answer"] and fb["exercise_id"] == first["exercise"]["id"]
    assert get_mastery(con, "u")[first["kc"]] == pytest.approx(fb["after"])
    assert s.step == 1 and (s.current() is None or s.current()["step"] == 2)


def test_reload_continues_with_the_same_pending_exercise(con):
    u = user(con)
    s = PathSession.start(con, u, seed=0)
    s.submit(wrong_answer(s.current()["exercise"]))
    pending = s.current()
    again = PathSession.load(con, u)
    assert again.current() == pending and again.step == 1
    assert again.last_feedback()["exercise_id"] == s.last_feedback()["exercise_id"]


def test_start_returns_existing_active_path(con):
    u = user(con)
    a = PathSession.start(con, u, seed=0)
    b = PathSession.start(con, u, seed=5)
    assert a.path_id == b.path_id and b.current() == a.current()


def test_s_agent_detour_survives_reload(con):
    u = user(con, K3=0.5, K4=0.6, K5=0.62, K13=0.9)
    s = PathSession.start(con, u, seed=0)
    for _ in range(2):                                   # sai 2 lần ở K3 -> tắc
        assert s.current()["kc"] == "K3"
        s.submit(wrong_answer(s.current()["exercise"]))
    again = PathSession.load(con, u)
    assert (again.current()["agent"], again.current()["kc"]) == ("S", "K4")
    again.submit(right_answer(again.current()["exercise"]))
    third = PathSession.load(con, u)
    assert (third.current()["agent"], third.current()["kc"]) == ("S", "K4")   # còn 1 bước S
    third.submit(right_answer(third.current()["exercise"]))
    assert PathSession.load(con, u).current()["kc"] == "K3"                  # quay lại KC cũ


def test_path_finishes_after_k_steps(con):
    u = user(con, scores={c: 2.0 for c in CRIT})
    s = PathSession.start(con, u, k=3, seed=0)
    for _ in range(3):
        s.submit(wrong_answer(s.current()["exercise"]))
    assert s.status == "done" and s.current() is None
    assert PathSession.load(con, u).status == "done"
    assert con.execute("SELECT COUNT(*) FROM attempt WHERE path_id = ?", (s.path_id,)).fetchone()[0] == 3


def practiced(con, name, n=3):
    """Ghi sẵn n câu đúng không gợi ý cho mọi KC (đủ bằng chứng để KC có mastery >= θ được coi là vững)."""
    for k in KCS:
        ex = con.execute("SELECT id FROM exercise WHERE kc = ? LIMIT 1", (k,)).fetchone()[0]
        con.executemany("INSERT INTO attempt(user_id, exercise_id, correct, hinted) VALUES (?,?,1,0)", [(name, ex)] * n)
    con.commit()
    return name


def test_path_with_no_open_goal_is_done_immediately(con):
    s = PathSession.start(con, practiced(con, user(con, scores={c: 4.9 for c in CRIT})), seed=0)
    assert s.status == "done" and s.current() is None


def test_high_essay_score_without_correct_answers_still_gets_exercises(con):
    s = PathSession.start(con, practiced(con, user(con, scores={c: 4.9 for c in CRIT}), n=2), seed=0)
    assert s.status == "active" and s.current() is not None


def test_submit_on_finished_path_raises(con):
    s = PathSession.start(con, practiced(con, user(con, scores={c: 4.9 for c in CRIT})), seed=0)
    with pytest.raises(RuntimeError):
        s.submit("x")


def test_load_without_path_returns_none(con):
    assert PathSession.load(con, user(con)) is None


def test_new_path_after_done_gets_new_id(con):
    u = user(con, scores={c: 2.0 for c in CRIT})
    a = PathSession.start(con, u, k=1, seed=0)
    a.submit(wrong_answer(a.current()["exercise"]))
    b = PathSession.start(con, u, k=1, seed=0)
    assert a.path_id != b.path_id and b.status == "active"


# --- E_p --------------------------------------------------------------------------
def test_e_p_formula():
    start = {"grammar": 2.0, "syntax": 3.0, "cohesion": 4.0}
    end = {"grammar": 2.6, "syntax": 3.2, "cohesion": 1.0}
    # chỉ tính tiêu chí mục tiêu: (0.6 + 0.2) / (3 + 2)
    assert e_p(start, end, ["grammar", "syntax"]) == pytest.approx(0.16)


def test_e_p_can_be_negative_and_none_without_room_to_improve():
    assert e_p({"grammar": 3.0}, {"grammar": 2.5}, ["grammar"]) == pytest.approx(-0.25)
    assert e_p({"grammar": 5.0}, {"grammar": 5.0}, ["grammar"]) is None
    assert e_p({"grammar": 3.0}, {"grammar": 4.0}, []) is None


# --- KnowLP-G (planner.policy = knowlp_g) ----------------------------------------
def test_knowlp_g_session_runs_full_k_and_interleaves(con):
    from src.config import load_settings
    cfg = load_settings()
    cfg = dict(cfg, planner=dict(cfg["planner"], policy="knowlp_g"))
    s = PathSession.start(con, user(con), seed=0, k=8, settings=cfg)
    while (cur := s.current()) is not None:
        assert cur["agent"] == "P" and cur["kc"] in {"K3", "K4", "K5", "K13"}     # chỉ KC của tiêu chí mục tiêu
        s.submit(right_answer(cur["exercise"]))
    hist = s.history()
    assert len(hist) == 8 and s.status == "done"                           # không dừng ở θ: đủ k bài
    assert len({h["kc"] for h in hist}) >= 2                               # xen kẽ, không dồn một KC
    reloaded = PathSession.load(con, "u", settings=cfg)
    assert reloaded.status == "done" and reloaded.step == 8


# --- web UI: mục tiêu chặng sau lấy từ bài viết mới nhất (cả bài kiểm tra round > 1) ----------
def test_latest_scores_uses_newest_essay_any_round(con):
    name = user(con)                                                    # round 1: grammar 2.5
    second = dict(zip(CRIT, [2.4, 3.5, 3.5, 3.5, 3.6, 3.5]))            # cohesion 2.4, grammar 3.6
    save_diagnosis(con, name, "essay " * 160, second, round_=2, init=False)
    s = PathSession.start(con, name, seed=0)
    assert "cohesion" in s.goal_criteria and "grammar" not in s.goal_criteria
