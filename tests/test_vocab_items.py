"""Sinh bài chọn nghĩa / điền từ: ngôn ngữ nghĩa, phương án nhiễu, ẩn đáp án, chấm."""
import json
import random

from src.config import load_settings
from src.kb.search import MACHINE_LABEL
from src.kb.store import get_word
from src.vocab.examples import build_examples
from src.vocab.items import card_meaning, fill_item, grade_item, graded_meaning, meaning_item, public
from tests.vocab_helpers import make_vocab_db

LEVELS = ["A1", "A2", "B1", "B2"]


def _db(tmp_path):
    con = make_vocab_db(tmp_path)
    build_examples(con, load_settings())
    return con


def test_graded_meaning_uses_vi_only_when_reviewed(tmp_path):
    con = _db(tmp_path)
    assert graded_meaning(get_word(con, "car")) == {"text": "xe hơi", "lang": "vi"}          # reviewed = 1
    assert graded_meaning(get_word(con, "apple")) == {"text": "quả táo", "lang": "vi"}       # nguồn manual
    assert graded_meaning(get_word(con, "motorbike")) == {"text": "aboutmotorbike", "lang": "en"}


def test_card_meaning_labels_machine(tmp_path):
    con = _db(tmp_path)
    assert card_meaning(get_word(con, "motorbike")) == {"vi": "xe máy", "vi_label": MACHINE_LABEL,
                                                        "en": "aboutmotorbike"}
    assert card_meaning(get_word(con, "car"))["vi_label"] is None


def test_meaning_item_four_distinct_options_answer_inside(tmp_path):
    con = _db(tmp_path)
    for w in ["bank", "car", "arrive", "big", "advice"]:
        it = meaning_item(con, w, random.Random(1), LEVELS)
        assert it["type"] == "mcq4" and it["prompt"] == w and len(it["options"]) == 4
        assert len(set(it["options"])) == 4 and it["answer"] in it["options"]


def test_meaning_item_options_same_language(tmp_path):
    con = _db(tmp_path)
    it = meaning_item(con, "car", random.Random(2), LEVELS)
    assert it["lang"] == "vi" and all(not o.startswith("about") for o in it["options"])
    it = meaning_item(con, "bank", random.Random(2), LEVELS)
    assert it["lang"] == "en" and all(o.startswith("about") for o in it["options"])


def test_distractors_share_no_content_token(tmp_path):
    con = _db(tmp_path)
    for seed in range(20):
        assert "xe máy" not in meaning_item(con, "car", random.Random(seed), LEVELS)["options"]


def test_distractors_widen_when_level_small(tmp_path):
    con = _db(tmp_path)
    it = meaning_item(con, "abandon", random.Random(3), LEVELS)              # động từ B2 duy nhất
    assert len(set(it["options"])) == 4 and "aboutabandon" in it["options"]


def test_meaning_item_deterministic_with_seed(tmp_path):
    con = _db(tmp_path)
    assert meaning_item(con, "bank", random.Random(5), LEVELS) == meaning_item(con, "bank", random.Random(5), LEVELS)


def test_fill_item_blank_and_answer_form(tmp_path):
    con = _db(tmp_path)
    it = fill_item(con, "apple", random.Random(1))
    assert it["type"] == "fill" and "___" in it["prompt"] and "apple" not in it["prompt"].lower()
    assert it["answer"] == ["apple"] and it["hint"]["first_letter"] == "a"
    assert it["hint"]["meaning"] == {"text": "quả táo", "lang": "vi"}


def test_fill_item_none_without_example(tmp_path):
    con = _db(tmp_path)
    assert fill_item(con, "chair", random.Random(1)) is None
    assert fill_item(con, "horse", random.Random(1)) is None


def test_public_has_no_answer(tmp_path):
    con = _db(tmp_path)
    f = fill_item(con, "apple", random.Random(1))
    m = meaning_item(con, "bank", random.Random(1), LEVELS)
    assert "answer" not in public(f) and "answer" not in public(m)
    assert "apple" not in json.dumps(public(f)).lower()
    assert public(m)["options"] == m["options"]


def test_grade_item(tmp_path):
    con = _db(tmp_path)
    m = meaning_item(con, "bank", random.Random(1), LEVELS)
    assert grade_item(m, m["options"].index(m["answer"])) is True
    assert grade_item(m, (m["options"].index(m["answer"]) + 1) % 4) is False
    f = fill_item(con, "apple", random.Random(1))
    assert grade_item(f, "Apple") is True and grade_item(f, "apples") is False


def test_public_fill_hides_word_and_reading_title(tmp_path):
    con = _db(tmp_path)
    f = fill_item(con, "accident", random.Random(1))            # dạng trong câu trùng từ gốc
    assert f["answer"] == ["accident"]
    p = public(f)
    assert "word" not in p and "reading_title" not in p
    assert "accident" not in json.dumps({k: v for k, v in p.items() if k != "hint"}).lower()


def test_fill_item_none_when_hint_contains_word(tmp_path):
    from src.vocab.items import leaks_word
    assert leaks_word("concerning or used in a trial", ["trial", "trials"])
    assert not leaks_word("a test of something", ["trial"]) and not leaks_word("trialogue", ["trial"])
    con = _db(tmp_path)
    con.execute("UPDATE vocab SET meaning_vi = 'an apple a day', meaning_vi_reviewed = 1 WHERE word = 'apple'")
    assert fill_item(con, "apple", random.Random(1)) is None
