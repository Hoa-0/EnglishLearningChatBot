"""Lịch sử mastery: ghi khi khởi tạo và mỗi lượt làm, dựng lại cho dữ liệu cũ."""
from datetime import datetime

from personal_helpers import add_ex, diagnose, make_db
from src import clock
from src.bkt.store import submit_attempt
from src.personal.history import backfill_history, history


def _rows(con, user="u"):
    return [dict(r) for r in con.execute("SELECT * FROM mastery_history WHERE user_id = ? ORDER BY id", (user,))]


def test_diagnosis_records_initial_history(tmp_path):
    con = make_db(tmp_path)
    eid, m = diagnose(con)
    rows = _rows(con)
    assert len(rows) == 14 and {r["source"] for r in rows} == {"essay"} and rows[0]["ref"] == f"essay:{eid}"
    assert {r["kc"]: r["p"] for r in rows} == m


def test_checkpoint_does_not_record(tmp_path):
    con = make_db(tmp_path)
    diagnose(con)
    diagnose(con, v=4.0, init=False)
    assert len(_rows(con)) == 14


def test_attempt_records_history_with_kind(tmp_path):
    con = make_db(tmp_path)
    diagnose(con)
    ex = add_ex(con)
    r1 = submit_attempt(con, "u", ex, "She goes to school every day.", path_id=None, drill_id=None, kind="placement")
    con.execute("INSERT INTO path(id, user_id, status, step, k, seed, state) VALUES ('p1','u','active',0,10,0,'{}')")
    con.execute("INSERT INTO drill(id, user_id, kc, status, k) VALUES ('d1','u','K4','active',5)")
    con.commit()
    submit_attempt(con, "u", ex, "x", path_id="p1", step=1)
    submit_attempt(con, "u", ex, "x", drill_id="d1")
    kinds = [r[0] for r in con.execute("SELECT kind FROM attempt ORDER BY id")]
    assert kinds == ["placement", "path", "drill"]
    h = [r for r in _rows(con) if r["source"] != "essay"]
    assert [r["source"] for r in h] == ["placement", "path", "drill"]
    assert h[0]["p"] == r1["after"] and h[0]["ref"].startswith("attempt:")


def test_backfill_from_attempts_idempotent(tmp_path):
    con = make_db(tmp_path)
    eid, m = diagnose(con)
    ex = add_ex(con)
    for ans in ("She goes to school every day.", "x", "x"):
        submit_attempt(con, "u", ex, ans, kind="placement")
    first_before = con.execute("SELECT mastery_before FROM attempt ORDER BY id LIMIT 1").fetchone()[0]
    con.execute("DELETE FROM mastery_history")
    con.commit()
    n = backfill_history(con)
    rows = _rows(con)
    init = {r["kc"]: r["p"] for r in rows if r["source"] == "essay"}
    assert init["K4"] == first_before and init["K1"] == m["K1"]
    assert len([r for r in rows if r["source"] != "essay"]) == 3 and n == len(rows)
    assert backfill_history(con) == 0


def test_backfill_skips_init_rows_when_two_init_essays(tmp_path):
    con = make_db(tmp_path)
    diagnose(con)
    diagnose(con, v=4.0)
    submit_attempt(con, "u", add_ex(con), "x", kind="drill")
    con.execute("DELETE FROM mastery_history")
    con.commit()
    backfill_history(con)
    assert {r["source"] for r in _rows(con)} == {"drill"}


def test_frozen_clock_timestamps(tmp_path):
    con = make_db(tmp_path)
    with clock.frozen(datetime(2026, 3, 1, 8, 0, 0)):
        diagnose(con)
        submit_attempt(con, "u", add_ex(con), "x", kind="review")
    assert con.execute("SELECT created_at FROM attempt").fetchone()[0] == "2026-03-01 08:00:00"
    assert con.execute("SELECT created_at FROM essay").fetchone()[0] == "2026-03-01 08:00:00"
    assert {r["at"] for r in _rows(con)} == {"2026-03-01 08:00:00"}
    assert history(con, "u")[-1]["source"] == "review"


def test_create_schema_backfills_existing_users(tmp_path):
    from src.db import create_schema
    con = make_db(tmp_path)
    diagnose(con)
    submit_attempt(con, "u", add_ex(con), "x", kind="drill")
    con.execute("DELETE FROM mastery_history")
    con.commit()
    create_schema(con)
    assert len(_rows(con)) == 15
    create_schema(con)
    assert len(_rows(con)) == 15
