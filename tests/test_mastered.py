"""KC viết chỉ "vững" khi mastery >= θ VÀ đã có đủ mastery.min_correct câu đúng không dùng gợi ý."""
import random
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from personal_helpers import add_ex, diagnose, make_db
from src import clock
from src.bkt.evidence import correct_counts, is_mastered
from src.bkt.store import submit_attempt
from src.config import load_criteria, load_kcs, load_settings
from src.kc.graph import SkillGraph
from src.planner.goals import select_goals
from src.planner.path import ExerciseBank, PathState, next_step
from src.ui_labels import kc_change, kc_level

CFG = load_settings()
UI = CFG["ui"]
CRIT = load_criteria()
KCS = [k["code"] for k in load_kcs()]
RIGHT, WRONG = "She goes to school every day.", "She go to school every day."


def _base(**kw):
    m = {k: 0.5 for k in KCS}
    m.update(kw)
    return m


def test_min_correct_is_three_in_settings():
    assert CFG["mastery"]["min_correct"] == 3


def test_is_mastered_needs_both_threshold_and_correct_answers():
    assert is_mastered(0.9, 3, CFG)
    assert not is_mastered(0.9, 2, CFG)            # mastery cao nhưng chưa đủ câu đúng
    assert not is_mastered(0.7, 10, CFG)           # đủ câu đúng nhưng dưới θ
    assert is_mastered(0.75, 3, CFG)               # cận dưới tính là vững


def test_correct_counts_skip_wrong_and_hinted_answers(tmp_path):
    con = make_db(tmp_path)
    diagnose(con, mastery=_base())
    ex = add_ex(con, "K4")
    submit_attempt(con, "u", ex, RIGHT, kind="drill")
    submit_attempt(con, "u", ex, RIGHT, kind="drill")
    submit_attempt(con, "u", ex, RIGHT, kind="drill", hinted=True, hint_weight=0.5)
    submit_attempt(con, "u", ex, WRONG, kind="drill")
    submit_attempt(con, "u", add_ex(con, "K1"), WRONG, kind="drill")   # sai → không tính
    assert correct_counts(con, "u") == {"K4": 2}
    assert correct_counts(con, "other") == {}


def test_goals_keep_high_mastery_kc_without_enough_correct_answers():
    scores = dict(zip(CRIT, [2.5, 3.5, 3.5, 2.9, 3.5, 3.5]))           # cohesion, phraseology < 3
    m = {k: 0.9 for k in KCS} | {"K8": 0.4, "K11": 0.4, "K12": 0.8}
    done = {"K12": 3, "K14": 3}                                          # K14 cùng tiêu chí phraseology
    assert select_goals(scores, m, correct=done)[1] == ["K8", "K11"]
    assert select_goals(scores, m, correct=done | {"K12": 2})[1] == ["K8", "K11", "K12"]   # chưa đủ câu đúng
    assert select_goals(scores, m, correct=None)[1] == ["K8", "K11"]                 # chỉ xét θ (môi trường RL cũ)


def test_path_state_goal_open_until_enough_correct_answers():
    st = PathState(goals=["K4"], min_correct=3)
    m = _base(K4=0.95)
    assert st.open_goals(m, 0.75) == ["K4"]
    st.correct["K4"] = 3
    assert st.open_goals(m, 0.75) == []
    assert PathState(goals=["K4"]).open_goals(m, 0.75) == []          # mặc định min_correct = 0: như cũ


def test_rule_planner_stays_on_goal_kc_until_enough_correct_answers():
    bank = ExerciseBank([{"id": i, "kc": "K1", "type": "fix", "difficulty": 0.5} for i in range(5)])
    st = PathState(goals=["K1"], min_correct=3, current="K1")
    m = _base(K1=0.95)
    rng = random.Random(0)
    kc, _, _ = next_step(st, m, SkillGraph(), bank, 0.75, 0.625, rng)
    assert kc == "K1"
    st.correct["K1"] = 3
    assert next_step(st, m, SkillGraph(), bank, 0.75, 0.625, rng) is None


def test_kc_level_caps_at_second_highest_without_enough_correct_answers():
    assert kc_level(0.9, 3, CFG) == {"label": "Vững", "level": 3}
    assert kc_level(0.9, 1, CFG) == {"label": "Khá", "level": 2, "need_correct": 2}
    assert kc_level(0.7, 0, CFG) == {"label": "Khá", "level": 2}
    assert kc_level(0.3, 0, CFG) == {"label": "Mới bắt đầu", "level": 0}


def test_kc_change_counts_the_new_correct_answer():
    assert kc_change(0.7, 0.9, 2, 3, CFG) == "up"       # câu đúng thứ 3 đưa lên Vững
    assert kc_change(0.7, 0.9, 0, 1, CFG) == "same"     # vẫn Khá
    assert kc_change(0.9, 0.95, 1, 2, CFG) == "same"


def test_review_entry_waits_for_third_correct_answer(tmp_path):
    con = make_db(tmp_path)
    with clock.frozen(datetime(2026, 5, 1, 10)):
        diagnose(con, mastery=_base(K4=0.7))
        ex = add_ex(con, "K4")
        box = lambda: con.execute("SELECT box FROM review_box WHERE user_id = 'u' AND kc = 'K4'").fetchone()
        r = submit_attempt(con, "u", ex, RIGHT, kind="drill")
        assert r["after"] >= 0.75 and box() is None       # qua θ nhưng mới 1 câu đúng
        submit_attempt(con, "u", ex, RIGHT, kind="drill")
        assert box() is None
        submit_attempt(con, "u", ex, RIGHT, kind="drill")
        assert box() is not None and box()[0] == 1
