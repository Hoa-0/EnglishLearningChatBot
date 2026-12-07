import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.bank.grade import grade
from src.bank.m2 import build_connective_rule
from src.bank.textbook import (
    connective_cloze,
    difficulty_for,
    order_exercise,
    split_sentences,
    validate_item,
)

CFG = {
    "order_sentences": [4, 8],
    "order_lead": 5,
    "difficulty": {"bissonnette": [0.2, 0.35, 0.5, 0.65, 0.8], "college_esl_writers": 0.7,
                   "british_council": {"A1": 0.2, "A2": 0.35, "B1": 0.5, "B2": 0.65, "C1": 0.8}},
}
SRC = {"book": "british_council", "level": "B1", "url": "https://example.org/p", "title": "A trip"}
PARA = ("Last summer I visited my aunt in Da Nang. The weather was very hot. "
        "However, we went to the beach every morning. Mr. Lam, her neighbour, lent us his boat. "
        "Therefore, we could visit the islands near the coast. It was the best holiday of my life.")
KCS = [{"code": "K11", "errant": ["CONJ"], "connective_from": ["ADV"],
        "connectives": ["however", "nevertheless", "therefore", "thus", "for example", "in addition",
                        "moreover", "because", "although"],
        "connective_synonyms": [["however", "nevertheless"], ["therefore", "thus"],
                                ["in addition", "moreover"]],
        "connective_meanings": {"contrast": ["however", "nevertheless", "although"],
                                "result": ["therefore", "thus"], "example": ["for example"],
                                "addition": ["in addition", "moreover"], "cause": ["because"]}}]
RULE = build_connective_rule(KCS)


# --- tách câu ----------------------------------------------------------
def test_split_sentences_keeps_abbreviations():
    s = split_sentences(PARA)
    assert len(s) == 6
    assert s[3] == "Mr. Lam, her neighbour, lent us his boat."


def test_split_sentences_handles_question_and_exclamation():
    assert split_sentences("Is it true? Yes! It is.") == ["Is it true?", "Yes!", "It is."]


# --- K12: sắp xếp câu ----------------------------------------------------
def test_order_exercise_shuffles_and_answer_is_original_order():
    e = order_exercise(PARA, SRC, 0.5, random.Random(0), CFG, kc="K12")
    assert e["type"] == "order" and e["kc"] == "K12"
    assert e["answer"] == split_sentences(PARA)
    assert sorted(e["options"]) == sorted(e["answer"]) and e["options"] != e["answer"]
    assert e["source"] == SRC and e["difficulty"] == 0.5
    order = [e["options"].index(s) for s in e["answer"]]
    assert grade(e, order)


def test_order_exercise_skips_too_short_paragraph():
    assert order_exercise("One. Two. Three.", SRC, 0.5, random.Random(0), CFG, kc="K12") is None


def test_long_paragraph_uses_topic_sentence_and_following_lead():
    long_para = " ".join(f"Sentence number {i} is here." for i in range(12))
    e = order_exercise(long_para, SRC, 0.5, random.Random(0), CFG, kc="K12")
    assert e["answer"] == split_sentences(long_para)[:5]
    assert e["source"]["sentences"] == "1-5"


# --- K11: che từ nối ------------------------------------------------------
def test_connective_cloze_one_item_per_connective():
    items = connective_cloze(PARA, SRC, 0.5, random.Random(0), RULE)
    assert [i["answer"] for i in items] == ["However", "Therefore"]
    for it in items:
        assert it["type"] == "mcq4" and it["kc"] == "K11" and len(it["options"]) == 4
        assert it["prompt"].count("___") == 1 and it["answer"] not in it["prompt"]
        assert it["answer"] in it["options"] and grade(it, it["answer"])
        assert it["source"]["connective"] == it["answer"].lower()


def test_cloze_prompt_is_previous_sentence_plus_target_sentence():
    items = connective_cloze(PARA, SRC, 0.5, random.Random(0), RULE)
    assert items[0]["prompt"] == "The weather was very hot. ___, we went to the beach every morning."
    assert items[0]["source"]["sentence"] == 3                     # câu thứ 3 của đoạn (đếm từ 1)


def test_cloze_in_first_sentence_has_no_previous_context():
    para = "Although it rained, we went out. It was cold. We came back. We slept."
    (it,) = connective_cloze(para, SRC, 0.5, random.Random(0), RULE)
    assert it["prompt"] == "___ it rained, we went out."


def test_cloze_distractors_never_share_meaning_group_with_answer():
    for seed in range(20):
        for it in connective_cloze(PARA, SRC, 0.5, random.Random(seed), RULE):
            others = [o for o in it["options"] if o != it["answer"]]
            assert len(set(o.lower() for o in it["options"])) == 4
            assert not any(RULE.same_group(o, it["answer"]) for o in others)


def test_cloze_distractors_never_share_meaning_with_answer():
    # "although" và "however" khác nhóm đồng nghĩa (khác vai trò ngữ pháp) nhưng cùng nghĩa đối lập:
    # không được cùng xuất hiện làm đáp án và phương án nhiễu
    for seed in range(30):
        for it in connective_cloze(PARA, SRC, 0.5, random.Random(seed), RULE):
            ans_m = RULE.meanings_of(it["answer"])
            others = [o for o in it["options"] if o != it["answer"]]
            assert all(not (RULE.meanings_of(o) & ans_m) for o in others), (it["answer"], others)
            ms = [frozenset(RULE.meanings_of(o)) for o in others]
            assert all(not (a & b) for i, a in enumerate(ms) for b in ms[i + 1:])   # nhiễu khác nghĩa nhau


def test_connective_without_meaning_raises():
    bad = [dict(KCS[0], connective_meanings={"contrast": ["however"]})]
    with pytest.raises(ValueError, match="nhóm nghĩa"):
        build_connective_rule(bad)


def test_cloze_keeps_capitalisation_of_slot():
    para = "I stayed at home because it was raining. It was cold. We read books. We slept early."
    (it,) = connective_cloze(para, SRC, 0.5, random.Random(0), RULE)
    assert it["answer"] == "because"
    assert all(o == o.lower() for o in it["options"])          # giữa câu -> chữ thường


def test_cloze_ignores_noun_use_after_article():
    rule = build_connective_rule([dict(KCS[0], connectives=KCS[0]["connectives"] + ["while"],
                                       connective_meanings={**KCS[0]["connective_meanings"],
                                                            "time": ["while"]})])
    para = ("I had to leave for a while. We met a while ago. It rained all the while. "
            "She read while he cooked.")
    items = connective_cloze(para, SRC, 0.5, random.Random(0), rule)
    assert [i["source"]["sentence"] for i in items] == [4]          # chỉ "while" là liên từ ở câu 4


def test_cloze_ignores_connective_inside_other_word():
    para = "The thusness of it. Whatever happens, we go. It is fine. We stay."
    assert connective_cloze(para, SRC, 0.5, random.Random(0), RULE) == []


# --- độ khó và kiểm tra bài nhập tay ---------------------------------------
def test_difficulty_by_source():
    assert difficulty_for({"book": "bissonnette", "volume": 2}, CFG) == 0.35
    assert difficulty_for({"book": "college_esl_writers"}, CFG) == 0.7
    assert difficulty_for({"book": "british_council", "level": "B2"}, CFG) == 0.65


def test_validate_item_reports_missing_fields_and_bad_answers():
    good = {"kc": "K8", "type": "fill", "prompt": "My coat is ___ the closet.", "answer": ["in"],
            "source": {"book": "bissonnette", "volume": 2, "url": "u", "exercise": "EX 8", "item": 1}}
    assert validate_item(good) == []
    assert any("answer" in e for e in validate_item(dict(good, answer=[])))
    assert any("source" in e for e in validate_item({k: v for k, v in good.items() if k != "source"}))
    mcq = dict(good, type="mcq4", options=["in", "on", "at"], answer="under")
    errs = validate_item(mcq)
    assert any("4 phương án" in e for e in errs) and any("không nằm trong" in e for e in errs)
    assert any("___" in e for e in validate_item(dict(good, prompt="No blank here.")))
