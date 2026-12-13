"""Bài kiểm tra đầu vào (thích ứng, cập nhật BKT) và lượt ôn (Leitner)."""
import json
from datetime import datetime

import pytest

from personal_helpers import add_ex, diagnose, make_db
from src import clock
from src.bkt.store import get_mastery, load_exercise
from src.config import load_kcs, load_settings
from src.personal.profile import get_profile, grammar_band, mark_skipped, placement_state
from src.personal.quiz import QuizSession
from src.planner.path import ExerciseBank
from src.planner.session import PathSession

KCS = [k["code"] for k in load_kcs()]
CFG = load_settings()
DIFFS = (0.1, 0.25, 0.4, 0.55, 0.7, 0.85, 1.0)


def _db(tmp_path, kcs=KCS, essay=True):
    con = make_db(tmp_path)
    for k in kcs:
        for i, d in enumerate(DIFFS):
            add_ex(con, k, "fix", d, prompt=f"wrong {k} {i}", answer=f"Right {k} {i}.")
    if essay:
        diagnose(con)
    return con


def _right(con, ex_id):
    return load_exercise(con, ex_id)["answer"]


def _start(con, kind="placement"):
    return QuizSession.start(con, "u", kind, settings=CFG, bank=ExerciseBank.from_db(con))


def _run(q, con, answer_fn):
    seen = []
    while (cur := q.current()) is not None:
        seen.append(cur)
        q.submit(answer_fn(cur))
        q.next()
    return seen


def test_grammar_band():
    bands = CFG["personal"]["placement"]["cefr_bands"]
    assert grammar_band(0.3, bands) == ("A2", "A2")
    assert grammar_band(0.6, bands) == ("B1", "B2")
    assert grammar_band(0.9, bands) == ("C1", "C2") and grammar_band(1.0, bands) == ("C1", "C2")


def test_placement_requires_essay(tmp_path):
    con = _db(tmp_path, essay=False)
    with pytest.raises(ValueError, match="bài viết"):
        _start(con)


def test_placement_covers_every_kc_then_extra(tmp_path):
    con = _db(tmp_path)
    q = _start(con)
    seen = _run(q, con, lambda c: _right(con, c["exercise"]["id"]))
    kcs = [c["kc"] for c in seen]
    assert len(seen) == 16 and kcs[:14] == sorted(KCS, key=lambda k: int(k[1:])) and set(kcs) == set(KCS)


def test_placement_ladder_moves(tmp_path):
    con = _db(tmp_path)
    q = _start(con)
    d0 = q.current()["exercise"]["difficulty"]
    q.submit(_right(con, q.current()["exercise"]["id"])); q.next()
    d1 = q.current()["exercise"]["difficulty"]
    q.submit("sai"); q.next()
    d2 = q.current()["exercise"]["difficulty"]
    assert d1 > d0 and d2 < d1


def test_placement_updates_mastery_and_profile(tmp_path):
    con = _db(tmp_path)
    m0 = get_mastery(con, "u")
    q = _start(con)
    _run(q, con, lambda c: _right(con, c["exercise"]["id"]))
    assert {r[0] for r in con.execute("SELECT DISTINCT kind FROM attempt")} == {"placement"}
    assert get_mastery(con, "u") != m0
    p = get_profile(con, "u")["grammar"]
    assert (p["level_low"], p["level_high"]) == ("C1", "C2") and p["detail"]["n"] == 16 and p["detail"]["correct"] == 16
    assert placement_state(con, "u") == "done"
    s = q.summary()
    assert s["correct"] == 16 and s["level"] == {"low": "C1", "high": "C2"} and len(s["changed"]) == 3
    with pytest.raises(ValueError, match="đã làm"):
        _start(con)


def test_placement_skips_kc_without_items(tmp_path):
    con = _db(tmp_path, kcs=[k for k in KCS if k != "K12"])
    q = _start(con)
    seen = _run(q, con, lambda c: "sai")
    assert "K12" not in {c["kc"] for c in seen} and len(seen) == 15


def test_placement_excludes_ambiguous_choose(tmp_path):
    con = _db(tmp_path, kcs=[k for k in KCS if k != "K1"])
    bad = add_ex(con, "K1", "choose", 0.5, prompt="Chọn câu viết đúng.", options=["Same text.", "same text."],
                 answer="Same text.")
    ok = add_ex(con, "K1", "fix", 0.9, prompt="wrong K1", answer="Right K1.")
    con.execute("UPDATE exercise SET options = ? WHERE id = ?", (json.dumps(["Same text.", "Same text."]), bad))
    con.commit()
    q = _start(con)
    assert q.current()["exercise"]["id"] == ok


def test_start_twice_returns_same_active(tmp_path):
    con = _db(tmp_path)
    assert _start(con).id == _start(con).id


def test_skip_marks_profile(tmp_path):
    con = _db(tmp_path)
    with con:
        mark_skipped(con, "u")
    assert placement_state(con, "u") == "skipped"
    assert _start(con).kind == "placement"                      # bỏ qua rồi vẫn làm được


def _due_two(con):
    con.executemany("INSERT INTO review_box(user_id, kc, box, due_on) VALUES ('u', ?, 1, '2026-05-01')",
                    [("K4",), ("K5",)])
    con.commit()


def test_review_updates_boxes(tmp_path):
    con = _db(tmp_path)
    _due_two(con)
    with clock.frozen(datetime(2026, 5, 2, 9)):
        q = _start(con, "review")
        seen = _run(q, con, lambda c: _right(con, c["exercise"]["id"]) if c["kc"] == "K4" or c["step"] == 3 else "sai")
        assert [c["kc"] for c in seen] == ["K4", "K4", "K5", "K5"]
        boxes = dict(con.execute("SELECT kc, box FROM review_box").fetchall())
        assert boxes == {"K4": 2, "K5": 1}
        assert {r[0] for r in con.execute("SELECT DISTINCT kind FROM attempt")} == {"review"}
        with pytest.raises(ValueError):
            _start(con, "review")                             # không còn KC đến hạn


def test_quiz_pending_is_reserved_for_path(tmp_path):
    con = _db(tmp_path)
    q = _start(con)
    pending = q.current()["exercise"]["id"]
    s = PathSession.start(con, "u", seed=0, bank=ExerciseBank.from_db(con), settings=CFG)
    assert s.current()["exercise"]["id"] != pending


def test_placement_summary_frozen_at_finish(tmp_path):
    from src.bkt.store import submit_attempt
    con = _db(tmp_path)
    q = _start(con)
    _run(q, con, lambda c: _right(con, c["exercise"]["id"]))
    before = q.summary()["changed"]
    ex = con.execute("SELECT id FROM exercise WHERE kc = ? LIMIT 1", (before[0]["kc"],)).fetchone()[0]
    for _ in range(3):
        submit_attempt(con, "u", ex, "sai", kind="drill")              # học tiếp sau bài kiểm tra
    assert QuizSession.load(con, "u", "placement").summary()["changed"] == before
