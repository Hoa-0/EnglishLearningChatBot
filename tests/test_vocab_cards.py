"""Thẻ ghi nhớ Leitner theo từ, đồng hồ giả qua nhiều ngày."""
from datetime import datetime, timedelta

from src import clock
from src.vocab import cards
from tests.vocab_helpers import make_vocab_db

IV = [1, 3, 7, 14, 30]
D0 = datetime(2026, 12, 20, 9, 0)


def _d(days):
    return (D0 + timedelta(days=days)).date().isoformat()


def test_introduce_box1_due_tomorrow(tmp_path):
    con = make_vocab_db(tmp_path)
    with clock.frozen(D0):
        assert cards.introduce(con, "u", "car", IV) == {"word": "car", "box": 1, "due_on": _d(1)}


def test_introduce_twice_keeps_box(tmp_path):
    con = make_vocab_db(tmp_path)
    with clock.frozen(D0):
        cards.introduce(con, "u", "car", IV)
    with clock.frozen(D0 + timedelta(days=1)):
        cards.rate(con, "u", "car", True, IV)
        assert cards.introduce(con, "u", "car", IV)["box"] == 2


def test_rate_new_word_goes_box1_even_if_forgotten(tmp_path):
    con = make_vocab_db(tmp_path)
    with clock.frozen(D0):
        assert cards.rate(con, "u", "car", True, IV)["box"] == 1
        assert cards.rate(con, "u", "bank", False, IV) == {"word": "bank", "box": 1, "due_on": _d(1)}


def test_rate_remember_climbs_boxes_over_days(tmp_path):
    con = make_vocab_db(tmp_path)
    day = 0
    with clock.frozen(D0):
        cards.introduce(con, "u", "car", IV)
    day = 1
    seen = []
    for _ in range(5):
        with clock.frozen(D0 + timedelta(days=day)):
            assert cards.due_words(con, "u", 30) == ["car"]
            r = cards.rate(con, "u", "car", True, IV)
        seen.append((r["box"], r["due_on"]))
        nxt = IV[r["box"] - 1]
        assert r["due_on"] == _d(day + nxt)
        day += nxt
    assert [b for b, _ in seen] == [2, 3, 4, 5, 5]


def test_rate_forget_back_to_box1(tmp_path):
    con = make_vocab_db(tmp_path)
    with clock.frozen(D0):
        cards.introduce(con, "u", "car", IV)
    with clock.frozen(D0 + timedelta(days=1)):
        cards.rate(con, "u", "car", True, IV)
    with clock.frozen(D0 + timedelta(days=4)):
        assert cards.rate(con, "u", "car", False, IV) == {"word": "car", "box": 1, "due_on": _d(5)}


def test_due_words_respects_clock(tmp_path):
    con = make_vocab_db(tmp_path)
    with clock.frozen(D0):
        for w in ["car", "bank", "bird"]:
            cards.introduce(con, "u", w, IV)
        assert cards.due_words(con, "u", 30) == []
        assert cards.count_due(con, "u") == 0
    with clock.frozen(D0 + timedelta(days=1)):
        assert cards.due_words(con, "u", 30) == ["bank", "bird", "car"]
        assert cards.due_words(con, "u", 2) == ["bank", "bird"]
        assert cards.count_due(con, "u") == 3


def test_reset_creates_or_demotes(tmp_path):
    con = make_vocab_db(tmp_path)
    with clock.frozen(D0):
        assert cards.reset(con, "u", "car", IV) == {"word": "car", "box": 1, "due_on": _d(1)}
    with clock.frozen(D0 + timedelta(days=1)):
        cards.rate(con, "u", "car", True, IV)
    with clock.frozen(D0 + timedelta(days=2)):
        assert cards.reset(con, "u", "car", IV) == {"word": "car", "box": 1, "due_on": _d(3)}


def test_cards_isolated_per_user(tmp_path):
    con = make_vocab_db(tmp_path)
    with clock.frozen(D0):
        cards.introduce(con, "a", "car", IV)
    with clock.frozen(D0 + timedelta(days=1)):
        assert cards.due_words(con, "b", 30) == [] and cards.count_due(con, "a") == 1
        assert cards.new_words(con, "b", ["car", "bank"]) == ["car", "bank"]
        assert cards.new_words(con, "a", ["car", "bank"]) == ["bank"]


def test_box_counts(tmp_path):
    con = make_vocab_db(tmp_path)
    with clock.frozen(D0):
        cards.introduce(con, "u", "car", IV)
        cards.introduce(con, "u", "bank", IV)
    with clock.frozen(D0 + timedelta(days=1)):
        cards.rate(con, "u", "car", True, IV)
    assert cards.box_counts(con, "u") == {1: 1, 2: 1}
