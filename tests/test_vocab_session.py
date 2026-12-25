"""Lượt học một nhóm: kế hoạch câu, ẩn đáp án, BKT theo nhóm, thẻ khi làm sai, nộp lặp, kết thúc."""
from datetime import datetime, timedelta

import pytest

from src import clock
from src.bkt.model import bkt_update
from src.config import load_settings
from src.vocab import cards
from src.vocab.examples import build_examples
from src.vocab.groups import get_group
from src.vocab.session import VocabSession, get_group_mastery
from tests.vocab_helpers import make_vocab_db

S = load_settings()
V = S["vocab"]
IV = S["personal"]["review"]["intervals_days"]
D0 = datetime(2026, 12, 20, 9, 0)


def _db(tmp_path):
    con = make_vocab_db(tmp_path)
    build_examples(con, S)
    return con


def _group(con, gid="A2-01"):
    return get_group(con, gid, V["group_size"], V["levels"])


def _right(s):
    it = s.pending_item()
    return it["options"].index(it["answer"]) if it["type"] == "mcq4" else it["answer"][0]


def _wrong(s):
    it = s.pending_item()
    return (it["options"].index(it["answer"]) + 1) % 4 if it["type"] == "mcq4" else "zzzz"


def test_start_plan_prioritises_unlearned_words(tmp_path):
    con = _db(tmp_path)
    g = _group(con)
    con.execute("INSERT INTO vocab_attempt(user_id, session_id, group_id, word, kind, answer, correct) "
                "VALUES ('u', 'old', 'A2-01', ?, 'meaning', '0', 1)", (g["words"][0],))
    con.commit()
    s = VocabSession.start(con, "u", g, S)
    words = [w for w, _ in s.state["plan"]]
    assert s.k == V["items_per_session"] and words[0] == g["words"][1] and g["words"][0] not in words[:10]


def test_plan_alternates_and_falls_back_to_meaning(tmp_path):
    con = _db(tmp_path)
    s = VocabSession.start(con, "u", _group(con), S)
    plan = dict((w, k) for w, k in s.state["plan"])
    assert s.state["plan"][0][1] == "meaning"
    assert plan["apple"] == "fill"                      # chỉ số 1, có câu ví dụ → điền từ
    assert plan["beach"] == "meaning"                   # chỉ số 3 nhưng không có câu ví dụ → chọn nghĩa


def test_current_hides_answer(tmp_path):
    con = _db(tmp_path)
    s = VocabSession.start(con, "u", _group(con), S)
    cur = s.current()
    assert cur["step"] == 0 and cur["k"] == 10 and "answer" not in cur["item"] and cur["reviewing"] is False


def test_current_stable_across_load(tmp_path):
    con = _db(tmp_path)
    s = VocabSession.start(con, "u", _group(con), S)
    a = s.current()
    b = VocabSession.load(con, "u", S).current()
    assert a == b


def test_submit_updates_group_mastery_with_bkt(tmp_path):
    con = _db(tmp_path)
    s = VocabSession.start(con, "u", _group(con), S)
    s.current()
    fb = s.submit(_right(s))
    want = bkt_update(V["init_mastery"], True, "mcq4", S["bkt"])
    assert fb["correct"] is True and fb["before"] == V["init_mastery"] and fb["after"] == pytest.approx(want)
    assert get_group_mastery(con, "u") == {"A2-01": pytest.approx(want)}


def test_wrong_answer_resets_card(tmp_path):
    con = _db(tmp_path)
    g = _group(con)
    with clock.frozen(D0):
        cards.introduce(con, "u", g["words"][0], IV)
    with clock.frozen(D0 + timedelta(days=1)):
        cards.rate(con, "u", g["words"][0], True, IV)
    with clock.frozen(D0 + timedelta(days=4)):
        cards.rate(con, "u", g["words"][0], True, IV)           # hộp 3
        s = VocabSession.start(con, "u", g, S)
        s.current()
        assert s.submit(_wrong(s))["correct"] is False
        s.next()
        s.current()
        s.submit(_wrong(s))
    boxes = cards.card_boxes(con, "u", g["words"][:2])
    assert boxes == {g["words"][0]: 1, g["words"][1]: 1}
    with clock.frozen(D0 + timedelta(days=4)):                  # cùng ngày giả lập, không theo ngày thật
        assert cards.due_words(con, "u", 30) == []                # hạn ngày mai
    with clock.frozen(D0 + timedelta(days=5)):
        assert set(cards.due_words(con, "u", 30)) == set(g["words"][:2])


def test_correct_answer_leaves_card(tmp_path):
    con = _db(tmp_path)
    s = VocabSession.start(con, "u", _group(con), S)
    s.current()
    s.submit(_right(s))
    assert cards.box_counts(con, "u") == {}


def test_double_submit_records_once(tmp_path):
    con = _db(tmp_path)
    s = VocabSession.start(con, "u", _group(con), S)
    s.current()
    a = s.submit(_right(s))
    b = VocabSession.load(con, "u", S).submit(0)
    assert a == b
    assert con.execute("SELECT COUNT(*) FROM vocab_attempt").fetchone()[0] == 1


def test_next_before_submit_raises(tmp_path):
    con = _db(tmp_path)
    s = VocabSession.start(con, "u", _group(con), S)
    s.current()
    with pytest.raises(ValueError):
        s.next()


def test_finishes_after_k_and_summary(tmp_path):
    con = _db(tmp_path)
    s = VocabSession.start(con, "u", _group(con), S)
    for i in range(s.k):
        s.current()
        s.submit(_right(s) if i % 2 == 0 else _wrong(s))
        s.next()
    assert s.status == "done" and s.current() is None and VocabSession.load(con, "u", S) is None
    sm = s.summary()
    assert sm["n"] == 10 and sm["correct"] == 5 and sm["group_id"] == "A2-01"
    assert sm["before"] == V["init_mastery"] and sm["after"] == get_group_mastery(con, "u")["A2-01"]
    assert sm["mastered"] == (sm["after"] >= S["mastery"]["theta"])


def test_start_closes_previous_active(tmp_path):
    con = _db(tmp_path)
    a = VocabSession.start(con, "u", _group(con), S)
    b = VocabSession.start(con, "u", _group(con, "A2-02") or _group(con), S)
    assert a.id != b.id and VocabSession.load(con, "u", S).id == b.id
    assert con.execute("SELECT status FROM vocab_session WHERE id = ?", (a.id,)).fetchone()[0] == "done"


def test_no_rows_in_kc_or_exercise(tmp_path):
    con = _db(tmp_path)
    before = [con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("kc", "exercise", "attempt")]
    s = VocabSession.start(con, "u", _group(con), S)
    for _ in range(s.k):
        s.current()
        s.submit(_right(s))
        s.next()
    assert [con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("kc", "exercise", "attempt")] == before


def _correct(con, user, words):
    for w in words:
        con.execute("INSERT INTO vocab_attempt(user_id, session_id, group_id, word, kind, answer, correct) "
                    "VALUES (?, 'x', 'A2-01', ?, 'meaning', '0', 1)", (user, w))
    con.commit()


def test_mastered_requires_min_correct_words(tmp_path):
    from src.vocab.session import group_status
    con = _db(tmp_path)
    g = _group(con)
    s = VocabSession.start(con, "u", g, S)
    for _ in range(s.k):
        s.current()
        s.submit(_right(s))
        s.next()
    sm = s.summary()
    assert sm["after"] >= S["mastery"]["theta"] and sm["mastered"] is False      # 10 từ đúng < 15
    st = group_status(con, "u", g, S)
    assert st == {"mastery": sm["after"], "mastered": False, "correct_words": 10, "need_words": 15}
    _correct(con, "u", g["words"][10:15])
    assert group_status(con, "u", g, S)["mastered"] is True
    assert group_status(con, "other", g, S) == {"mastery": None, "mastered": False, "correct_words": 0,
                                                "need_words": 15}


def test_small_group_needs_all_words(tmp_path):
    from src.vocab.session import group_status
    con = _db(tmp_path)
    a1 = get_group(con, "A1-01", V["group_size"], V["levels"])               # 4 từ
    con.execute("INSERT INTO vocab_mastery(user_id, group_id, p) VALUES ('u', 'A1-01', 0.9)")
    _correct(con, "u", a1["words"][:3])
    assert group_status(con, "u", a1, S)["need_words"] == 4 and group_status(con, "u", a1, S)["mastered"] is False
    _correct(con, "u", a1["words"][3:])
    assert group_status(con, "u", a1, S)["mastered"] is True
