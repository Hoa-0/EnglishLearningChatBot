import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.bank.grade import grade, normalize


def ex(type_, answer, options=None, kc="K3"):
    return {"type": type_, "answer": answer, "options": options, "kc": kc}


# --- chuẩn hóa ---------------------------------------------------------
def test_normalize_whitespace_quotes_and_hyphen_spacing():
    assert normalize("  He  said ‘hi’ .  ") == "He said 'hi'."
    assert normalize("a well - known “fact”") == 'a well-known "fact"'
    assert normalize("I do n't know") == "I don't know"


# --- choose / mcq4 -----------------------------------------------------
def test_choose_accepts_text_or_index_of_option():
    e = ex("choose", "He goes home.", ["He go home.", "He goes home."])
    assert grade(e, "He goes home.") and grade(e, 1)
    assert not grade(e, "He go home.") and not grade(e, 0)


def test_mcq4_ignores_extra_spaces_but_not_case():
    e = ex("mcq4", "However", ["However", "Because", "Although", "So that"])
    assert grade(e, "  However ") and grade(e, 0)
    assert not grade(e, "however") and not grade(e, "Because")


def test_choose_options_differing_only_in_case_have_one_right_answer():
    e = ex("choose", "I want to become a journalist.",
           ["I want to become a Journalist.", "I want to become a journalist."], kc="K2")
    assert grade(e, 1) and not grade(e, 0)


def test_out_of_range_index_is_wrong():
    assert not grade(ex("mcq4", "a", ["a", "b"]), 5)


# --- fill --------------------------------------------------------------
def test_fill_accepts_any_listed_answer_case_insensitive():
    e = ex("fill", ["Who is", "Who's"])
    assert grade(e, "who is") and grade(e, "WHO'S") and grade(e, " Who’s ")
    assert not grade(e, "Whose")


def test_fill_single_string_answer():
    assert grade(ex("fill", "have lived"), "Have  lived")


# --- fix ---------------------------------------------------------------
def test_fix_ignores_spacing_and_quote_style():
    e = ex("fix", "I don't watch TV every day.")
    assert grade(e, "I don’t watch TV  every day .")


def test_fix_is_case_sensitive_for_capitalisation_errors():
    e = ex("fix", "Some people just watch TV the whole day.", kc="K2")
    assert not grade(e, "Some people just watch tv the whole day.")


def test_fix_tolerates_missing_final_period_only_if_answer_matches_otherwise():
    e = ex("fix", "He goes to school every day.")
    assert not grade(e, "He goes to school every day")      # dấu câu là một phần của câu trả lời


# --- order -------------------------------------------------------------
SENTS = ["First sentence.", "Second sentence.", "Third sentence."]


def test_order_accepts_sentences_in_correct_order():
    e = ex("order", SENTS, options=[SENTS[2], SENTS[0], SENTS[1]], kc="K12")
    assert grade(e, SENTS)
    assert not grade(e, [SENTS[1], SENTS[0], SENTS[2]])


def test_order_accepts_option_indices():
    e = ex("order", SENTS, options=[SENTS[2], SENTS[0], SENTS[1]], kc="K12")
    assert grade(e, [1, 2, 0])
    assert not grade(e, [0, 1, 2])


def test_order_wrong_length_is_wrong():
    e = ex("order", SENTS, options=SENTS, kc="K12")
    assert not grade(e, SENTS[:2])


def test_unknown_type_raises():
    import pytest
    with pytest.raises(ValueError):
        grade(ex("essay", "x"), "x")


def test_empty_answer_is_wrong():
    assert not grade(ex("fill", "have"), "   ")
    assert not grade(ex("fix", "A b c."), None)


def test_single_correct_option():
    from src.bank.grade import single_correct_option
    base = {"type": "mcq4", "options": ["a", "b", "c", "d"]}
    assert single_correct_option({**base, "answer": "b"}) is True
    assert single_correct_option({**base, "answer": "z"}) is False                         # 0 phương án đúng
    assert single_correct_option({**base, "options": ["a", "b", "a", "c"], "answer": "a"}) is False   # 2 đúng (trùng)
    assert single_correct_option({**base, "options": ["a", "b", "A", "c"], "answer": "a"}) is True    # khác hoa thường: 1 đúng
    assert single_correct_option({"type": "fix", "options": None, "answer": "Right."}) is True
