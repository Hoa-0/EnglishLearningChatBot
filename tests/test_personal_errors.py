"""Sổ lỗi: lỗi từ bài viết, bài làm sai, hội thoại; ẩn chỉnh sửa bị bỏ qua."""
from datetime import datetime

from personal_helpers import add_ex, diagnose, make_db
from src import clock
from src.bkt.store import submit_attempt
from src.personal.errors import backfill_errors, error_counts, list_errors, log_error

TEXT = "I like it. She go to school every day."


def _diag():
    s = TEXT.index("go")
    return {"edits": [
        {"sentence": 1, "type": "R:VERB:SVA", "orig": "go", "correction": "goes", "kc": "K4",
         "char_start": s, "char_end": s + 2},
        {"sentence": 0, "type": "R:OTHER", "orig": "like", "correction": "love", "kc": None,
         "char_start": 2, "char_end": 6},
    ]}


def test_essay_edits_logged_with_sentence(tmp_path):
    con = make_db(tmp_path)
    eid, _ = diagnose(con, diag=_diag(), text=TEXT)
    items = list_errors(con, "u")
    assert len(items) == 1
    e = items[0]
    assert (e["kc"], e["source"], e["error_type"]) == ("K4", "essay", "R:VERB:SVA")
    assert e["original"] == "She go to school every day." and e["correction"] == "She goes to school every day."
    assert e["link"] == f"/essays/{eid}"


def test_wrong_attempt_logged_right_not(tmp_path):
    con = make_db(tmp_path)
    diagnose(con)
    ex = add_ex(con)
    submit_attempt(con, "u", ex, "She goes to school every day.", kind="drill")
    submit_attempt(con, "u", ex, "She going to school.", kind="drill")
    items = list_errors(con, "u")
    assert [(i["source"], i["original"], i["correction"]) for i in items] == [
        ("exercise", "She going to school.", "She goes to school every day.")]


def test_ignored_edit_hidden_then_shown(tmp_path):
    con = make_db(tmp_path)
    eid, _ = diagnose(con, diag=_diag(), text=TEXT)
    con.execute("INSERT INTO edit_decision(essay_id, edit_index, decision) VALUES (?, 0, 'ignore')", (eid,))
    con.commit()
    assert list_errors(con, "u") == [] and error_counts(con, "u") == {}
    con.execute("DELETE FROM edit_decision")
    con.commit()
    assert len(list_errors(con, "u")) == 1


def test_backfill_errors_idempotent(tmp_path):
    con = make_db(tmp_path)
    diagnose(con, diag=_diag(), text=TEXT)
    submit_attempt(con, "u", add_ex(con), "x", kind="drill")
    con.execute("DELETE FROM error_log")
    con.commit()
    assert backfill_errors(con) == 2
    assert backfill_errors(con) == 0
    assert {i["source"] for i in list_errors(con, "u")} == {"essay", "exercise"}


def test_conversation_source_accepted(tmp_path):
    con = make_db(tmp_path)
    with con:
        log_error(con, "u", "K4", "R:VERB:SVA", "He go.", "He goes.", "conversation", "talk:1:2")
    assert list_errors(con, "u", source="conversation")[0]["link"] == "/talk/talk"


def test_error_counts_last_7_days(tmp_path):
    con = make_db(tmp_path)
    diagnose(con)
    ex = add_ex(con)
    with clock.frozen(datetime(2026, 3, 1, 9)):
        submit_attempt(con, "u", ex, "x", kind="drill")
    with clock.frozen(datetime(2026, 3, 9, 9)):
        submit_attempt(con, "u", ex, "y", kind="drill")
        assert error_counts(con, "u") == {"K4": 1}
        assert len(list_errors(con, "u", kc="K4")) == 2 and list_errors(con, "u", kc="K5") == []
