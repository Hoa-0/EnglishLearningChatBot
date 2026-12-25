import json
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.bank.answers import right_answer, wrong_answer
from src.bkt.store import get_mastery, save_diagnosis
from src.config import load_criteria, load_edges, load_kcs
from src.db import connect, create_schema, load_graph
from src.kc.graph import SkillGraph
from src.planner.agents import pick_exercise, start_node
from src.planner.goals import select_goals
from src.planner.path import ExerciseBank, PathState, next_step, run_path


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
G = SkillGraph()
THETA = 0.75
THETA_PRE = 0.625
DONE = {k: 3 for k in KCS}                    # đủ câu đúng: chỉ còn điều kiện θ


def mastery(**kw):
    m = {k: 0.9 for k in KCS}
    m.update(kw)
    return m


# --- chọn mục tiêu ----------------------------------------------------------
def test_goals_are_criteria_below_3():
    scores = dict(zip(CRIT, [2.5, 3.5, 3.5, 2.9, 3.5, 3.5]))           # cohesion, phraseology < 3
    crit, kcs = select_goals(scores, mastery(K8=0.4, K11=0.4, K12=0.8), correct=DONE)
    assert crit == ["cohesion", "phraseology"]
    assert kcs == ["K8", "K11"]                                        # K12 đã vững (0.8 >= θ)


def test_goals_fall_back_to_two_lowest_criteria():
    scores = dict(zip(CRIT, [3.6, 3.2, 3.9, 3.4, 3.1, 4.0]))           # syntax 3.2, grammar 3.1 thấp nhất
    crit, kcs = select_goals(scores, mastery(K3=0.5, K9=0.5), correct=DONE)
    assert crit == ["syntax", "grammar"]
    assert kcs == ["K3", "K9"]


def test_goals_empty_when_all_goal_kcs_mastered():
    scores = dict(zip(CRIT, [2.0] * 6))
    assert select_goals(scores, mastery(), correct=DONE)[1] == []


# --- P-Agent: lần ngược -------------------------------------------------------
def test_start_node_backtracks_to_weak_prerequisite_on_longest_chain():
    # K10 cần K3, K4, K9; K3 và K9 chưa vững; K9 có chuỗi dài hơn (K2 -> K9) -> chọn nhánh K9; K2 đã vững
    m = mastery(K10=0.3, K3=0.4, K9=0.5)
    assert start_node("K10", m, G, THETA) == "K9"


def test_start_node_goes_all_the_way_back():
    m = mastery(K12=0.3, K11=0.4, K10=0.4, K9=0.4, K2=0.4)
    assert start_node("K12", m, G, THETA) == "K2"


def test_start_node_returns_goal_when_prerequisites_mastered():
    assert start_node("K10", mastery(K10=0.3), G, THETA) == "K10"


# --- D-Agent ------------------------------------------------------------------
def ex(i, d, kc="K3"):
    return {"id": i, "kc": kc, "difficulty": d}


def test_d_agent_picks_difficulty_closest_to_mastery():
    cands = [ex(1, 0.2), ex(2, 0.5), ex(3, 0.8)]
    assert pick_exercise(cands, 0.45, {}, random.Random(0))["difficulty"] == 0.5


def test_d_agent_skips_seen_exercises():
    cands = [ex(1, 0.2), ex(2, 0.5), ex(3, 0.8)]
    assert pick_exercise(cands, 0.45, {2: 7}, random.Random(0))["id"] == 1      # 0.2 gần 0.45 hơn 0.8


def test_d_agent_reuses_least_recently_seen_when_all_seen():
    cands = [ex(1, 0.2), ex(2, 0.5), ex(3, 0.8)]
    assert pick_exercise(cands, 0.45, {1: 5, 2: 9, 3: 2}, random.Random(0))["id"] == 3


def test_d_agent_breaks_ties_randomly_but_reproducibly():
    cands = [ex(i, 0.5) for i in range(20)]
    picks = {pick_exercise(cands, 0.5, {}, random.Random(s))["id"] for s in range(10)}
    assert len(picks) > 1
    assert pick_exercise(cands, 0.5, {}, random.Random(3)) == pick_exercise(cands, 0.5, {}, random.Random(3))


def test_d_agent_none_when_kc_has_no_exercise():
    assert pick_exercise([], 0.5, {}, random.Random(0)) is None


# --- P-Agent trong next_step ----------------------------------------------------
def fake_bank(n=30):
    return ExerciseBank([ex(100 * int(k[1:]) + i, (0.2, 0.5, 0.8)[i % 3], k) for k in KCS for i in range(n)])


def test_next_step_keeps_current_kc_until_mastered():
    st = PathState(goals=["K10"], current="K3")
    m = mastery(K10=0.3, K3=0.5, K9=0.5)
    kc, e, agent = next_step(st, m, G, fake_bank(), THETA, THETA_PRE, random.Random(0))
    assert kc == "K3" and agent == "P" and e["kc"] == "K3"


def test_next_step_moves_on_when_current_mastered():
    st = PathState(goals=["K10"], current="K3")
    m = mastery(K10=0.3, K3=0.8, K9=0.5)
    kc, _, _ = next_step(st, m, G, fake_bank(), THETA, THETA_PRE, random.Random(0))
    assert kc == "K9"


def test_next_step_none_when_all_goals_mastered():
    st = PathState(goals=["K10"], current=None)
    assert next_step(st, mastery(), G, fake_bank(), THETA, THETA_PRE, random.Random(0)) is None


# --- ngưỡng riêng cho tiên quyết (θ_pre = 0.625 ≈ điểm 3,5) ----------------------
def test_prerequisite_at_or_above_theta_pre_is_not_backtracked():
    # K9 = 0.65 >= θ_pre: coi là đủ nền tảng dù < θ; chỉ K3 (0.4) còn yếu
    m = mastery(K10=0.3, K3=0.4, K9=0.65)
    assert start_node("K10", m, G, THETA_PRE) == "K3"
    assert start_node("K10", mastery(K10=0.3, K3=0.7, K9=0.65), G, THETA_PRE) == "K10"


def test_next_step_leaves_prerequisite_once_it_reaches_theta_pre():
    st = PathState(goals=["K10"], current="K3")                     # K3 là tiên quyết, không phải mục tiêu
    m = mastery(K10=0.3, K3=0.65, K9=0.65)
    kc, _, _ = next_step(st, m, G, fake_bank(), THETA, THETA_PRE, random.Random(0))
    assert kc == "K10"


def test_next_step_keeps_goal_kc_until_theta_not_theta_pre():
    st = PathState(goals=["K10"], current="K10")
    m = mastery(K10=0.65)                                            # >= θ_pre nhưng < θ
    kc, _, _ = next_step(st, m, G, fake_bank(), THETA, THETA_PRE, random.Random(0))
    assert kc == "K10"


def test_settings_define_theta_pre_between_goal_score_and_theta():
    from src.config import load_settings
    s = load_settings()
    assert s["planner"]["theta_pre"] == 0.625
    assert (s["goals"]["score_threshold"] - 1) / 4 < s["planner"]["theta_pre"] < s["mastery"]["theta"]


# --- run_path trên DB tạm ---------------------------------------------------------
@pytest.fixture
def con(tmp_path):
    c = connect(tmp_path / "t.db")
    create_schema(c)
    load_graph(c, load_kcs(), load_edges())
    rows = []
    for k in KCS:
        for i in range(30):
            rows.append((k, "fix", f"wrong {k} {i}", None, json.dumps(f"Right {k} {i}."),
                         (0.2, 0.5, 0.8)[i % 3], json.dumps({"corpus": "test"})))
    c.executemany("INSERT INTO exercise(kc,type,prompt,options,answer,difficulty,source) VALUES (?,?,?,?,?,?,?)", rows)
    c.commit()
    return c


def diagnose(con, user, scores, **override):
    save_diagnosis(con, user, "essay " * 160, scores)
    for k, p in override.items():
        con.execute("UPDATE mastery SET p = ? WHERE user_id = ? AND kc = ?", (p, user, k))
    con.commit()


def always(correct):
    return lambda e: right_answer(e) if correct else wrong_answer(e)


def test_run_path_first_step_is_prerequisite_not_goal(con):
    scores = dict(zip(CRIT, [3.5, 2.5, 3.5, 3.5, 3.5, 3.5]))         # syntax < 3 -> K9, K10 là mục tiêu
    diagnose(con, "u", scores, K10=0.3, K9=0.5, K3=0.4, K4=0.9, K2=0.9)
    trace = run_path(con, "u", always(True), seed=0)
    assert trace[0]["kc"] == "K9" and trace[0]["kc"] != "K10" and trace[0]["agent"] == "P"


def test_run_path_needs_three_correct_answers_even_when_essay_score_is_high(con):
    diagnose(con, "u", {c: 4.9 for c in CRIT})                      # mastery 0.95 mọi KC, chưa làm câu nào
    trace = run_path(con, "u", always(True), k=50, seed=0)
    per_kc = {}
    for t in trace:
        per_kc[t["kc"]] = per_kc.get(t["kc"], 0) + 1
    assert trace and set(per_kc.values()) == {3}                    # mỗi KC mục tiêu đúng 3 câu rồi dừng
    assert run_path(con, "u", always(True), k=50, seed=1) == []     # lộ trình sau: đã vững hết, dừng ngay


def test_run_path_logs_attempts_and_never_repeats_when_bank_is_large(con):
    diagnose(con, "u", {c: 2.0 for c in CRIT})
    trace = run_path(con, "u", always(False), k=10, seed=0)
    assert len(trace) == 10
    ids = [t["exercise_id"] for t in trace]
    assert len(set(ids)) == len(ids)
    rows = con.execute("SELECT step, agent, path_id, exercise_id FROM attempt ORDER BY id").fetchall()
    assert [r["step"] for r in rows] == list(range(1, 11)) and {r["agent"] for r in rows} <= {"P", "S"}
    assert len({r["path_id"] for r in rows}) == 1 and [r["exercise_id"] for r in rows] == ids
    assert get_mastery(con, "u")[trace[-1]["kc"]] == pytest.approx(trace[-1]["after"])


def test_run_path_does_not_repeat_exercises_from_earlier_paths(con):
    diagnose(con, "u", {c: 2.0 for c in CRIT})
    first = {t["exercise_id"] for t in run_path(con, "u", always(False), k=10, seed=0)}
    second = {t["exercise_id"] for t in run_path(con, "u", always(False), k=10, seed=0)}
    assert not first & second


def test_run_path_stops_when_goals_reached(con):
    scores = dict(zip(CRIT, [3.5, 2.9, 3.5, 3.5, 3.5, 3.5]))         # syntax: K9, K10 mục tiêu
    diagnose(con, "u", scores, K2=0.9, K3=0.9, K4=0.9, K9=0.7, K10=0.7)
    trace = run_path(con, "u", always(True), k=10, seed=0)
    assert 0 < len(trace) < 10
    m = get_mastery(con, "u")
    assert m["K9"] >= THETA and m["K10"] >= THETA


def test_run_path_with_random_learner_100_times(con):
    rng = random.Random(1)
    for i in range(100):
        scores = {c: round(rng.uniform(1.0, 5.0), 1) for c in CRIT}
        diagnose(con, f"r{i}", scores)
        learner = lambda e: right_answer(e) if rng.random() < 0.5 else wrong_answer(e)   # noqa: E731
        trace = run_path(con, f"r{i}", learner, k=10, seed=i)
        assert len(trace) <= 10
        assert all(t["agent"] in ("P", "S") and t["kc"] in KCS for t in trace)


# --- ExerciseBank.pick: D-Agent nhanh (nhóm theo độ khó), cùng quy tắc với pick_exercise ----------
def big_bank():
    rows = [{"id": i, "kc": "K3", "difficulty": d, "type": "fix"}
            for i, d in enumerate([0.2] * 300 + [0.5] * 300 + [0.8] * 300)]
    return ExerciseBank(rows)


def test_bank_pick_closest_difficulty_unseen():
    b = big_bank()
    e = b.pick("K3", 0.45, {}, random.Random(0))
    assert e["difficulty"] == 0.5 and e["type"] == "fix"
    seen = {i: 1 for i in range(300, 600)}                 # mọi bài 0.5 đã làm
    assert b.pick("K3", 0.45, seen, random.Random(0))["difficulty"] == 0.2


def test_bank_pick_ties_between_equidistant_levels():
    b = big_bank()
    diffs = {b.pick("K3", 0.35, {}, random.Random(s))["difficulty"] for s in range(40)}
    assert diffs == {0.2, 0.5}


def test_bank_pick_never_returns_seen_while_unseen_exist():
    b = big_bank()
    seen = {i: 1 for i in range(300, 599)}                  # chỉ còn bài 599 ở mức 0.5
    assert b.pick("K3", 0.5, seen, random.Random(0))["id"] == 599


def test_bank_pick_least_recent_when_all_seen():
    b = ExerciseBank([ex(1, 0.2), ex(2, 0.5), ex(3, 0.8)])
    assert b.pick("K3", 0.45, {1: 5, 2: 9, 3: 2}, random.Random(0))["id"] == 3
    assert b.pick("K9", 0.5, {}, random.Random(0)) is None


def test_bank_pick_reproducible():
    b = big_bank()
    assert b.pick("K3", 0.5, {}, random.Random(7)) == b.pick("K3", 0.5, {}, random.Random(7))
