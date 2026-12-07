import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.bank.answers import right_answer, wrong_answer
from src.bkt.store import save_diagnosis
from src.config import load_criteria, load_edges, load_kcs, load_settings
from src.db import connect, create_schema, load_graph
from src.planner.path import run_path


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


def diagnose(con, user, scores, **override):
    save_diagnosis(con, user, "essay " * 160, scores)
    for k, p in override.items():
        con.execute("UPDATE mastery SET p = ? WHERE user_id = ? AND kc = ?", (p, user, k))
    con.commit()


def wrong_on(*kcs):
    return lambda e: wrong_answer(e) if e["kc"] in kcs else right_answer(e)


GRAMMAR_LOW = dict(zip(CRIT, [3.5, 3.5, 3.5, 3.5, 2.5, 3.5]))     # chỉ grammar < 3 -> K3, K4, K5 (+K13 nếu < θ)


def grammar_user(con, user="u"):
    diagnose(con, user, GRAMMAR_LOW, K3=0.5, K4=0.6, K5=0.62, K13=0.9)     # K13 (MR3) đã vững
    return user


def agents(trace):
    return [(t["agent"], t["kc"]) for t in trace]


# --- tiêu chí ngày 7 ----------------------------------------------------------
def test_always_wrong_on_k3_inserts_k4_then_returns_to_k3(con):
    trace = run_path(con, grammar_user(con), wrong_on("K3"), k=10, seed=0)
    a = agents(trace)
    assert a[:2] == [("P", "K3"), ("P", "K3")]            # 2 lần sai liên tiếp -> tắc
    assert a[2:4] == [("S", "K4"), ("S", "K4")]           # K4 là KC tương đồng của K3 có mastery thấp nhất
    assert a[4] == ("P", "K3")                             # quay lại KC cũ


def test_similar_kc_with_lowest_mastery_is_chosen(con):
    # K4 tương đồng với K3 và K13 (MR3); khi K4 tắc, chọn KC tương đồng có mastery thấp hơn
    diagnose(con, "u", GRAMMAR_LOW, K3=0.62, K4=0.5, K5=0.9, K13=0.6)
    a = agents(run_path(con, "u", wrong_on("K4"), k=10, seed=0))
    assert a[2:4] == [("S", "K13"), ("S", "K13")]


def test_always_right_has_no_s_branch(con):
    trace = run_path(con, grammar_user(con), wrong_on(), k=10, seed=0)
    assert trace and all(t["agent"] == "P" for t in trace)


def test_stuck_on_kc_without_similar_pair_continues_with_p_agent(con):
    # chỉ cohesion < 3; K11 đã đủ vững (>= θ_pre) nên lộ trình ở K12, KC không có cặp tương đồng
    scores = dict(zip(CRIT, [2.5, 3.5, 3.5, 3.5, 3.5, 3.5]))
    diagnose(con, "u", scores, K11=0.9, K12=0.4)
    trace = run_path(con, "u", wrong_on("K12"), k=10, seed=0)
    assert len(trace) == 10 and agents(trace) == [("P", "K12")] * 10


def test_ablation_flag_disables_s_agent(con):
    cfg = load_settings()
    cfg["planner"] = dict(cfg["planner"], use_s_agent=False)
    trace = run_path(con, grammar_user(con), wrong_on("K3"), k=10, seed=0, settings=cfg)
    assert [t["agent"] for t in trace] == ["P"] * 10


def test_no_nesting_and_at_most_one_branch_per_kc(con):
    # sai mọi KC: K3 tắc -> nhánh S K4 (K4 cũng sai nhưng không lồng nhánh); quay lại K3 vẫn tắc
    # nhưng K3 đã dùng nhánh S trong lộ trình này -> không chèn lần hai
    trace = run_path(con, grammar_user(con), wrong_on(*KCS), k=10, seed=0)
    a = agents(trace)
    assert sum(1 for x in a if x[0] == "S") == 2
    assert a.count(("P", "K3")) == 8


def test_new_path_resets_branch_budget(con):
    user = grammar_user(con)
    run_path(con, user, wrong_on(*KCS), k=10, seed=0)
    con.execute("UPDATE mastery SET p = 0.5 WHERE user_id = ? AND kc = 'K3'", (user,))
    con.commit()
    second = run_path(con, user, wrong_on(*KCS), k=10, seed=1)
    assert any(t["agent"] == "S" for t in second)


def test_s_steps_are_logged_with_agent_s(con):
    run_path(con, grammar_user(con), wrong_on("K3"), k=10, seed=0)
    rows = con.execute("SELECT step, agent, exercise_id FROM attempt ORDER BY id").fetchall()
    assert [r["agent"] for r in rows][2:4] == ["S", "S"]
    kc_of = {r["id"]: r["kc"] for r in con.execute("SELECT id, kc FROM exercise")}
    assert [kc_of[r["exercise_id"]] for r in rows][2:4] == ["K4", "K4"]


def test_tau_is_in_settings():
    p = load_settings()["planner"]
    assert p["tau"] > 0 and p["stuck_window"] == 2 and p["detour_len"] == 2 and "use_s_agent" in p
