"""Luyện thêm theo điểm ngữ pháp: chỉ chọn bài của điểm, BKT vẫn theo KC; thống kê theo điểm."""
import json

import pytest

from src.bkt.store import get_mastery
from src.config import load_settings
from src.drill import DrillSession
from src.grammar.stats import point_stats
from tests.personal_helpers import add_ex, diagnose, make_db

CFG = load_settings()


def _right(con, ex_id):
    return json.loads(con.execute("SELECT answer FROM exercise WHERE id = ?", (ex_id,)).fetchone()[0])


@pytest.fixture
def con(tmp_path):
    c = make_db(tmp_path)
    for i in range(8):                                             # bài K5 thuộc art_the
        eid = add_ex(c, "K5", "fix", prompt=f"The money {i} is good.", answer=f"Money {i} is good.")
        c.execute("INSERT INTO exercise_point VALUES (?, 'K5', 'art_the')", (eid,))
    for i in range(8):                                             # bài K5 thuộc art_a_an
        eid = add_ex(c, "K5", "fix", prompt=f"He is engineer {i}.", answer=f"He is an engineer {i}.")
        c.execute("INSERT INTO exercise_point VALUES (?, 'K5', 'art_a_an')", (eid,))
    c.commit()
    diagnose(c, "u")
    return c


def _run(con, d, n, right=True):
    ids = []
    for _ in range(n):
        cur = d.current()
        if cur is None:
            break
        eid = cur["exercise"]["id"]
        ids.append(eid)
        d.submit(_right(con, eid) if right else "x")
        d.next()
    return ids


def _point_ids(con, point):
    return {r[0] for r in con.execute("SELECT exercise_id FROM exercise_point WHERE point = ?", (point,))}


def test_point_drill_only_picks_point_exercises(con):
    d = DrillSession.start(con, "u", "K5", settings=CFG, point="art_the")
    ids = _run(con, d, 5)
    assert len(ids) == 5 and set(ids) <= _point_ids(con, "art_the") and d.point == "art_the"
    assert con.execute("SELECT point FROM drill WHERE id = ?", (d.id,)).fetchone()[0] == "art_the"


def test_point_drill_updates_kc_mastery(con):
    before = get_mastery(con, "u")["K5"]
    d = DrillSession.start(con, "u", "K5", settings=CFG, point="art_the")
    _run(con, d, 1)
    assert get_mastery(con, "u")["K5"] != before


def test_point_drill_skips_own_exercises(con):
    add_ex(con, "K5", "fix", owner="u", prompt="I saw cat today.", answer="I saw a cat today.",
           source={"essay_id": 1, "edit_index": 0})
    d = DrillSession.start(con, "u", "K5", settings=CFG, point="art_a_an")
    assert set(_run(con, d, 5)) <= _point_ids(con, "art_a_an")


def test_point_drill_reuses_oldest_when_exhausted(tmp_path):
    c = make_db(tmp_path, "x.db")
    for i in range(2):
        eid = add_ex(c, "K5", "fix", prompt=f"The cash {i} is here.", answer=f"Cash {i} is here.")
        c.execute("INSERT INTO exercise_point VALUES (?, 'K5', 'art_the')", (eid,))
    add_ex(c, "K5", "fix", prompt="He is pilot.", answer="He is a pilot.")
    c.commit()
    diagnose(c, "u")
    d = DrillSession.start(c, "u", "K5", settings=CFG, point="art_the")
    ids = _run(c, d, 5)
    assert len(ids) == 5 and set(ids) == _point_ids(c, "art_the")


def test_point_without_exercises_raises(con):
    with pytest.raises(ValueError, match="chưa có bài"):
        DrillSession.start(con, "u", "K5", settings=CFG, point="art_other_det")


def test_point_of_other_kc_raises(con):
    with pytest.raises(ValueError):
        DrillSession.start(con, "u", "K5", settings=CFG, point="sva_be")


def test_kc_drill_unchanged(con):
    own = add_ex(con, "K5", "fix", owner="u", prompt="I saw cat today.", answer="I saw a cat today.",
                 source={"essay_id": 1, "edit_index": 0})
    d = DrillSession.start(con, "u", "K5", settings=CFG)
    assert d.point is None and d.current()["exercise"]["id"] == own


def test_point_stats_counts_and_recent(con):
    d = DrillSession.start(con, "u", "K5", settings=CFG, point="art_the")
    d.k = 12
    con.execute("UPDATE drill SET k = 12 WHERE id = ?", (d.id,))
    con.commit()
    _run(con, d, 6, right=True)
    _run(con, d, 6, right=False)
    st = point_stats(con, "u", 10)
    assert st["art_the"]["n"] == 12 and st["art_the"]["correct"] == 6
    assert st["art_the"]["recent_n"] == 10 and st["art_the"]["recent_correct"] == 4
    assert point_stats(con, "other", 10) == {}
