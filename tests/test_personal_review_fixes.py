"""Các lỗi do review tìm ra sau khi làm phần cá nhân hóa (mỗi test tái hiện một lỗi)."""
import importlib.util
import json
import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from personal_helpers import add_ex, diagnose, make_db
from src import clock
from src.bkt.store import submit_attempt
from src.config import load_settings
from src.personal.errors import list_errors, log_essay
from src.personal.quiz import QuizSession
from src.planner.path import ExerciseBank

ROOT = Path(__file__).resolve().parents[1]
CFG = load_settings()


def test_wrong_choose_logs_option_text_not_index(tmp_path):
    con = make_db(tmp_path)
    diagnose(con)
    ex = add_ex(con, "K4", "choose", options=["She go home.", "She goes home."], answer="She goes home.",
                prompt="Chọn câu viết đúng.")
    submit_attempt(con, "u", ex, 0, kind="drill")
    e = list_errors(con, "u")[0]
    assert (e["original"], e["correction"]) == ("She go home.", "She goes home.")


def test_old_diag_without_spans_not_logged_until_rebuilt(tmp_path):
    con = make_db(tmp_path)
    eid, _ = diagnose(con, text="She go home. It were fine.")
    old = {"edits": [{"sentence": 0, "type": "R:VERB:SVA", "orig": "go", "correction": "goes", "kc": "K4"}]}
    with con:
        assert log_essay(con, "u", eid, "She go home. It were fine.", old) == 0      # chỉ số cũ sẽ lệch khi dựng lại
    assert list_errors(con, "u") == []


def test_ensure_spans_rebuild_logs_with_new_indices(tmp_path, monkeypatch):
    import server.corrections as corr
    con = make_db(tmp_path)
    text = "She go home every day with me."
    eid, _ = diagnose(con, text=text)
    con.execute("INSERT INTO essay_diag(essay_id, data) VALUES (?, ?)", (eid, json.dumps({"edits": [{"orig": "go"}]})))
    con.commit()
    s = text.index("go")
    monkeypatch.setattr(corr, "rebuild_edits", lambda *a, **k: [
        {"sentence": 0, "type": "R:VERB:SVA", "orig": "go", "correction": "goes", "kc": "K4",
         "char_start": s, "char_end": s + 2}])
    monkeypatch.setattr(corr, "_errant_rules", lambda: (None, None))
    monkeypatch.setattr(corr, "_annotator", lambda: None)
    row = con.execute("SELECT * FROM essay WHERE id = ?", (eid,)).fetchone()
    corr.ensure_spans(con, row, {"edits": [{"orig": "go"}]})
    e = list_errors(con, "u")
    assert len(e) == 1 and e[0]["ref"] == f"{eid}:0" and e[0]["correction"] == "She goes home every day with me."


def test_chat_guard_covers_pending_quiz_answer(tmp_path):
    from server.chat_flow import pending_answer_keys
    con = make_db(tmp_path)
    for k in [f"K{i}" for i in range(1, 15)]:
        add_ex(con, k, "fix", 0.5, prompt=f"wrong {k}", answer=f"Right answer {k}.")
    diagnose(con)
    q = QuizSession.start(con, "u", "placement", settings=CFG, bank=ExerciseBank.from_db(con))
    key = json.loads(con.execute("SELECT answer FROM exercise WHERE id = ?", (q.pending,)).fetchone()[0])
    assert key in pending_answer_keys(con, "u")


def test_example_for_kc_ignores_other_users_essays(tmp_path):
    from src.chat.context import example_for_kc
    con = make_db(tmp_path)
    add_ex(con, "K4", "fix", owner="A", prompt="Private sentence of A.", answer="Private sentence of A fixed.")
    assert example_for_kc(con, "K4") is None
    add_ex(con, "K4", "fix", prompt="Bank wrong.", answer="Bank right.")
    assert example_for_kc(con, "K4") == ("Bank wrong.", "Bank right.")


def test_purge_removes_personal_data(tmp_path):
    spec = importlib.util.spec_from_file_location("purge_users", ROOT / "scripts" / "purge_users.py")
    purge_users = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(purge_users)
    con = make_db(tmp_path)
    diagnose(con)
    own = add_ex(con, "K4", owner="u")
    keep = add_ex(con, "K4")
    submit_attempt(con, "u", own, "x", kind="drill")
    with con:
        con.execute("INSERT INTO learner_profile(user_id, skill, status) VALUES ('u', 'grammar', 'done')")
        con.execute("INSERT INTO review_box(user_id, kc, box, due_on) VALUES ('u', 'K4', 1, '2026-01-01')")
        con.execute("INSERT INTO quiz(id, user_id, kind, status, k, state) VALUES ('q', 'u', 'review', 'done', 0, '{}')")
    purge_users.purge(con, ["u"])
    for t in ("learner_profile", "error_log", "review_box", "mastery_history", "quiz"):
        assert con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0, t
    ids = {r[0] for r in con.execute("SELECT id FROM exercise")}
    assert own not in ids and keep in ids


def test_bank_loads_from_unmigrated_db(tmp_path):
    con = sqlite3.connect(tmp_path / "old.db")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE exercise (id INTEGER PRIMARY KEY, kc TEXT, type TEXT, difficulty REAL)")
    con.execute("INSERT INTO exercise VALUES (1, 'K4', 'fix', 0.5)")
    assert [e["id"] for e in ExerciseBank.from_db(con).candidates("K4")] == [1]


def test_own_source_label():
    from server.exercise_view import source_label
    assert source_label({"corpus": "own", "essay_id": 12, "edit_index": 3}) == "Từ bài viết của bạn (bài 12)"


def test_review_kc_without_items_is_rescheduled(tmp_path):
    con = make_db(tmp_path)
    diagnose(con)
    add_ex(con, "K4")                                                # K4 có bài, K12 không có bài nào
    con.executemany("INSERT INTO review_box(user_id, kc, box, due_on) VALUES ('u', ?, 2, '2026-05-01')",
                    [("K4",), ("K12",)])
    con.commit()
    with clock.frozen(datetime(2026, 5, 2, 9)):
        q = QuizSession.start(con, "u", "review", settings=CFG, bank=ExerciseBank.from_db(con))
        while (cur := q.current()) is not None:
            q.submit("She goes to school every day.")
            q.next()
        due = dict(con.execute("SELECT kc, due_on FROM review_box").fetchall())
        assert due["K12"] > "2026-05-02"                             # không kẹt "đến hạn" mãi
        assert due["K4"] > "2026-05-02"                              # chỉ 1/2 câu có bài: vẫn tính kết quả


def test_case_only_edit_gets_choose_now_case_sensitive(tmp_path):
    from src.personal.own_exercises import build_own_exercises
    text = "We went there on monday with our good friends."
    s = text.index("monday")
    d = {"edits": [{"sentence": 0, "type": "R:ORTH", "orig": "monday", "correction": "Monday", "kc": "K2",
                    "char_start": s, "char_end": s + 6}]}
    con = make_db(tmp_path)
    eid, m = diagnose(con, text=text)
    with con:
        build_own_exercises(con, "u", eid, text, d, m, {"K2": 0.9}, 0.5, CFG["bank"])
    assert sorted(r[0] for r in con.execute("SELECT type FROM exercise WHERE owner_user_id = 'u'")) == ["choose", "fix"]


def test_quote_only_difference_makes_no_exercise(tmp_path):
    from src.personal.own_exercises import variants_from_essay
    text = "He said it was a very good day for all of us."
    s = text.index("said")
    d = {"edits": [{"sentence": 0, "type": "R:PUNCT", "orig": "said", "correction": "said ", "kc": "K2",
                    "char_start": s, "char_end": s + 4}]}
    assert variants_from_essay(text, d, {"K2": 0.9}, 0.5, CFG["bank"]) == []
