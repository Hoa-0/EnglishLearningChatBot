import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.bank.errant_bank import (
    align_essays,
    dedupe,
    difficulty_for,
    is_clean,
    make_exercises,
)
from src.bank.m2 import Variant

BANK_CFG = {
    "min_words": 8,
    "max_words": 30,
    "seed": 42,
    "difficulty": {"wi_A": 0.3, "wi_B": 0.6, "wi_C": 0.85, "fce": 0.65},
}

VARIANT = Variant(sentence_index=3, kc="K3", label="VERB:TENSE", op="R", etype="R:VERB:TENSE",
                  wrong="I live here since 2020 with my family.",
                  correct="I have lived here since 2020 with my family.")
META = {"corpus": "wi", "level": "A", "file": "A.train.gold.bea19.m2",
        "essay_id": "1-140178", "cefr": "A2"}


# --- dò câu M2 vào bài viết gốc ----------------------------------------
def test_align_essays_follows_order_and_ignores_whitespace():
    essays = ["My town is big.  It has a lake.", "I dont know.\n\nSee you."]
    sents = [["My", "town", "is", "big", "."], ["It", "has", "a", "lake", "."],
             ["I", "do", "nt", "know", "."], ["See", "you", "."]]
    assert align_essays(sents, essays) == [0, 0, 1, 1]


def test_align_essays_normalises_curly_quotes():
    assert align_essays([["It", "’s", "fine", "."]], ["It’s fine."]) == [0]
    assert align_essays([["It", "'s", "fine", "."]], ["It’s fine."]) == [0]


def test_align_essays_raises_when_sentence_not_found():
    with pytest.raises(ValueError, match="câu 1"):
        align_essays([["Hello", "."], ["Missing", "."]], ["Hello. Other text."])


# --- lọc ---------------------------------------------------------------
def test_is_clean_word_bounds():
    assert is_clean("one two three four five six seven eight", BANK_CFG)
    assert not is_clean("one two three four five six seven", BANK_CFG)
    assert not is_clean(" ".join(["w"] * 31), BANK_CFG)


def test_is_clean_rejects_strange_characters():
    base = "This is a normal sentence with eight words"
    assert is_clean(base + ", costing £5 (or $6)!", BANK_CFG)
    assert not is_clean(base + " 😀", BANK_CFG)
    assert not is_clean(base + " ×", BANK_CFG)
    assert not is_clean(base + " <br>", BANK_CFG)


def test_is_clean_rejects_unbalanced_brackets_and_quotes():
    base = "This is a normal sentence with eight words"
    assert is_clean(base + ' (really) and "yes".', BANK_CFG)
    assert not is_clean("In 1999), " + base, BANK_CFG)
    assert not is_clean(base + " (and more", BANK_CFG)
    assert not is_clean(base + ' "and more', BANK_CFG)


# --- độ khó ------------------------------------------------------------
def test_difficulty_by_corpus_and_level():
    assert difficulty_for("wi", "A", BANK_CFG) == 0.3
    assert difficulty_for("wi", "C", BANK_CFG) == 0.85
    assert difficulty_for("fce", None, BANK_CFG) == 0.65


# --- sinh bài ----------------------------------------------------------
def test_make_exercises_builds_choose_and_fix():
    choose, fix = make_exercises(VARIANT, META, 0.3, random.Random(0))
    assert choose["type"] == "choose" and fix["type"] == "fix"
    assert sorted(choose["options"]) == sorted([VARIANT.wrong, VARIANT.correct])
    assert choose["answer"] == VARIANT.correct
    assert fix["prompt"] == VARIANT.wrong
    assert fix["answer"] == VARIANT.correct and fix["options"] is None
    for ex in (choose, fix):
        assert ex["kc"] == "K3" and ex["difficulty"] == 0.3 and ex["cefr"] == "A2"
        assert ex["source"] == {"corpus": "wi", "file": "A.train.gold.bea19.m2", "essay_id": "1-140178",
                                "sentence": 3, "errant": "R:VERB:TENSE"}


def test_relabel_is_recorded_in_source():
    v = Variant(3, "K11", "ADV", "R", "R:ADV", "It rained, nevertheless we went.",
                "It rained, however we went.", relabel="connective")
    for ex in make_exercises(v, META, 0.3, random.Random(0)):
        assert ex["kc"] == "K11"
        assert ex["source"]["errant"] == "R:ADV" and ex["source"]["relabel"] == "connective"
    plain = make_exercises(VARIANT, META, 0.3, random.Random(0))[0]
    assert "relabel" not in plain["source"]


def test_choose_option_order_is_shuffled_but_reproducible():
    orders = {tuple(make_exercises(VARIANT, META, 0.3, random.Random(s))[0]["options"]) for s in range(20)}
    assert len(orders) == 2                                    # cả hai vị trí đều xuất hiện
    a = make_exercises(VARIANT, META, 0.3, random.Random(7))[0]["options"]
    b = make_exercises(VARIANT, META, 0.3, random.Random(7))[0]["options"]
    assert a == b


def test_dedupe_keeps_first_per_kc_and_wrong_sentence():
    other_meta = dict(META, essay_id="2-000001")
    items = [(VARIANT, META), (VARIANT, other_meta),
             (Variant(0, "K5", "DET", "M", "M:DET", VARIANT.wrong, "x"), META)]
    kept = dedupe(items)
    assert [(v.kc, m["essay_id"]) for v, m in kept] == [("K3", "1-140178"), ("K5", "1-140178")]
