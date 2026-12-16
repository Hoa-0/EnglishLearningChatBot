"""Bài "phần in đậm" cho bài từ lỗi cá nhân: đánh dấu chỗ khác nhau, chấm, ngữ cảnh trợ lý, sổ lỗi."""
import random

from personal_helpers import diagnose, make_db
from src.bank.focus import fill, has_focus, mark_change, plain, split_focus
from src.bank.grade import grade
from src.bank.m2 import Variant
from src.chat.context import exercise_context
from src.personal.errors import list_errors, log_attempt
from src.personal.own_exercises import focus_exercises


def test_mark_replacement():
    assert mark_change("But nobody think about it.", "But nobody thinks about it.") == \
        ("But nobody **think** about it.", "think", "thinks")


def test_mark_insertion_and_deletion_take_neighbour():
    assert mark_change("We decided not think about it.", "We decided not to think about it.") == \
        ("We decided not **think** about it.", "think", "to think")
    p, w, c = mark_change("There was no one at the home.", "There was no one at home.")
    assert (w, c) == ("the home.", "home.") and p == "There was no one at **the home.**"
    p, w, c = mark_change("I like it a lot", "I like it a lot .")       # cuối câu: lấy từ phía trước
    assert (p, w, c) == ("I like it a **lot**", "lot", "lot .")


def test_mark_same_sentence_is_none():
    assert mark_change("Fine.", "Fine.") is None


def test_split_fill_plain():
    p = "She **go** to school."
    assert split_focus(p) == ("She ", "go", " to school.") and plain(p) == "She go to school."
    assert fill(p, "goes") == "She goes to school."
    assert split_focus("No marks.") is None and split_focus("**a** and **b**") is None


def _exs():
    v = Variant(sentence_index=0, kc="K4", label="VERB:SVA", op="R", etype="R:VERB:SVA",
                wrong="But nobody think about it .", correct="But nobody thinks about it .")
    return focus_exercises(v, {"corpus": "own", "file": None, "essay_id": 1}, 0.5, random.Random(0))


def test_focus_exercises_grade_only_the_span():
    choose, fix = _exs()
    assert choose["type"] == "choose" and fix["type"] == "fix" and has_focus(choose) and has_focus(fix)
    assert choose["prompt"] == fix["prompt"] == "But nobody **think** about it ."
    assert sorted(choose["options"]) == ["think", "thinks"] and fix["answer"] == "thinks"
    assert grade(fix, "thinks") and not grade(fix, "think") and not grade(fix, "Thinks")
    assert grade(choose, choose["options"].index("thinks"))


def test_context_and_error_log_use_full_sentences(tmp_path):
    _, fix = _exs()
    ctx = exercise_context(fix, answer="think", correct=False)
    assert ctx["wrong_sentence"] == "But nobody think about it ." and ctx["changes"] == [("think", "thinks")]
    assert "cả câu: But nobody thinks about it ." in ctx["key_text"]
    assert ctx["type_vi"] == "Sửa phần in đậm cho đúng"
    con = make_db(tmp_path)
    diagnose(con)
    log_attempt(con, "u", 1, fix, "thinkk")
    e = list_errors(con, "u", source="exercise")[0]
    assert (e["original"], e["correction"]) == ("But nobody thinkk about it .", "But nobody thinks about it .")
