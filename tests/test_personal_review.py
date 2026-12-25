"""Lịch ôn Leitner theo KC (đồng hồ giả)."""
from datetime import date, datetime

from personal_helpers import add_ex, diagnose, make_db
from src import clock
from src.bkt.store import submit_attempt
from src.personal.review import apply_result, backfill_review, due_kcs, maybe_enter, next_review_on

IV = [1, 3, 7, 14, 30]


def _box(con, kc, user="u"):
    r = con.execute("SELECT box, due_on FROM review_box WHERE user_id = ? AND kc = ?", (user, kc)).fetchone()
    return tuple(r) if r else None


def test_enters_only_when_kc_becomes_mastered(tmp_path):
    con = make_db(tmp_path)
    with clock.frozen(datetime(2026, 5, 1, 10)):
        diagnose(con, mastery={**{f"K{i}": 0.5 for i in range(1, 15)}, "K1": 0.8, "K4": 0.7})
        assert _box(con, "K1") is None                     # khởi tạo từ bài viết không tính
        ex = add_ex(con, "K4")
        for _ in range(3):                                 # câu đúng thứ 3 mới đủ điều kiện vững
            r = submit_attempt(con, "u", ex, "She goes to school every day.", kind="drill")
        assert r["after"] >= 0.75 and r["correct_after"] == 3
        assert _box(con, "K4") == (1, "2026-05-02")
    assert maybe_enter(con, "u", "K4", False, True, IV) is False      # đã có trong lịch
    assert maybe_enter(con, "u", "K5", True, True, IV) is False       # đã vững từ trước: không vào lại


def test_box_progression_with_fake_clock(tmp_path):
    con = make_db(tmp_path)
    with clock.frozen(datetime(2026, 5, 1)), con:
        maybe_enter(con, "u", "K4", False, True, IV)
    steps = [(datetime(2026, 5, 2), True, (2, "2026-05-05")), (datetime(2026, 5, 5), True, (3, "2026-05-12")),
             (datetime(2026, 5, 12), False, (1, "2026-05-13"))]
    for when, ok, want in steps:
        with clock.frozen(when), con:
            apply_result(con, "u", "K4", ok, IV)
        assert _box(con, "K4") == want
    con.execute("UPDATE review_box SET box = 5")
    with clock.frozen(datetime(2026, 6, 1)), con:
        apply_result(con, "u", "K4", True, IV)
    assert _box(con, "K4") == (5, "2026-07-01")


def test_due_kcs_order_and_cap(tmp_path):
    con = make_db(tmp_path)
    con.executemany("INSERT INTO review_box(user_id, kc, box, due_on) VALUES ('u', ?, 1, ?)",
                    [("K1", "2026-05-03"), ("K2", "2026-05-01"), ("K3", "2026-05-02"), ("K4", "2026-05-09")])
    con.commit()
    with clock.frozen(datetime(2026, 5, 3)):
        assert due_kcs(con, "u", 4) == ["K2", "K3", "K1"]
        assert due_kcs(con, "u", 2) == ["K2", "K3"]
        assert next_review_on(con, "u") == date(2026, 5, 1)


def test_backfill_review_idempotent(tmp_path):
    con = make_db(tmp_path)
    diagnose(con, mastery={f"K{i}": 0.5 for i in range(1, 15)} | {"K4": 0.7})
    ex = add_ex(con, "K4")
    for _ in range(3):
        submit_attempt(con, "u", ex, "She goes to school every day.", kind="drill")
    con.execute("DELETE FROM review_box")
    con.commit()
    with clock.frozen(datetime(2026, 5, 10)):
        assert backfill_review(con, 0.75, 4, IV) == 0      # chưa đủ 4 câu đúng
        assert backfill_review(con, 0.75, 3, IV) == 1
        assert backfill_review(con, 0.75, 3, IV) == 0
    assert _box(con, "K4") == (1, "2026-05-11")
