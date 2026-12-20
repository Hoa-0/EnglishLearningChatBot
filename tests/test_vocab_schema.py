"""Luyện từ vựng: bảng mới, DB cũ, xóa hồ sơ, khối cấu hình."""
from scripts.purge_users import purge
from src.config import load_settings
from src.db import connect, create_schema
from tests.vocab_helpers import make_vocab_db

TABLES = {"vocab_example", "vocab_card", "vocab_mastery", "vocab_attempt", "vocab_session"}


def _tables(con):
    return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_vocab_tables_exist(tmp_path):
    assert TABLES <= _tables(make_vocab_db(tmp_path))


def test_create_schema_idempotent_on_old_db(tmp_path):
    con = connect(tmp_path / "old.db")
    con.execute("CREATE TABLE vocab (word TEXT PRIMARY KEY)")
    con.commit()
    create_schema(con)
    create_schema(con)
    assert TABLES <= _tables(con)


def test_purge_removes_vocab_rows(tmp_path):
    con = make_vocab_db(tmp_path)
    for u in ("Lan", "Minh"):
        con.execute("INSERT INTO vocab_card(user_id, word, box, due_on) VALUES (?, 'car', 1, '2026-12-21')", (u,))
        con.execute("INSERT INTO vocab_mastery(user_id, group_id, p) VALUES (?, 'A2-01', 0.2)", (u,))
        con.execute("INSERT INTO vocab_session(id, user_id, group_id, status, step, k, state) "
                    "VALUES (?, ?, 'A2-01', 'active', 0, 10, '{}')", ("s" + u, u))
        con.execute("INSERT INTO vocab_attempt(user_id, session_id, group_id, word, kind, answer, correct, "
                    "mastery_before, mastery_after) VALUES (?, ?, 'A2-01', 'car', 'meaning', '0', 1, 0.1, 0.2)",
                    (u, "s" + u))
    con.commit()
    purge(con, ["Lan"])
    for t in TABLES - {"vocab_example"}:
        assert con.execute(f"SELECT COUNT(*) FROM {t} WHERE user_id='Lan'").fetchone()[0] == 0
        assert con.execute(f"SELECT COUNT(*) FROM {t} WHERE user_id='Minh'").fetchone()[0] == 1


def test_settings_vocab_block():
    v = load_settings()["vocab"]
    assert v["group_size"] == 20 and v["init_mastery"] == 0.1 and v["levels"] == ["A1", "A2", "B1", "B2"]
