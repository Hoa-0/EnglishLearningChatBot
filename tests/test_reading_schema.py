"""Đọc hiểu: bảng, xóa hồ sơ, cắt bài, khối cấu hình."""
from scripts.purge_users import purge
from src.config import load_settings
from src.reading.text import trim_passage
from tests.personal_helpers import make_db

TABLES = {"reading_text", "reading_question", "reading_attempt", "reading_mastery"}


def test_tables_exist_and_purge(tmp_path):
    con = make_db(tmp_path)
    assert TABLES <= {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for u in ("Lan", "Minh"):
        con.execute("INSERT INTO reading_attempt(user_id, reading_id, question_id, answer, correct, skill) "
                    "VALUES (?, 'r', 1, 0, 1, 'R_MAIN')", (u,))
        con.execute("INSERT INTO reading_mastery(user_id, skill, p) VALUES (?, 'R_MAIN', 0.5)", (u,))
    con.commit()
    purge(con, ["Lan"])
    for t in ("reading_attempt", "reading_mastery"):
        assert [r[0] for r in con.execute(f"SELECT user_id FROM {t}")] == ["Minh"]


def _para(n, tag):
    return " ".join(f"{tag}{i}." if i % 10 == 9 else f"{tag}{i}" for i in range(n))


def test_trim_keeps_short():
    t = _para(100, "a")
    assert trim_passage(t, 900) == t


def test_trim_at_paragraph():
    t = "\n".join([_para(400, "a"), _para(400, "b"), _para(400, "c")])
    out = trim_passage(t, 900)
    assert out == "\n".join([_para(400, "a"), _para(400, "b")])


def test_trim_long_paragraph_at_sentence():
    t = _para(1000, "a")
    out = trim_passage(t, 900)
    assert len(out.split()) <= 900 and out.endswith(".") and len(out.split()) >= 890


def test_settings_block():
    r = load_settings()["reading"]
    assert r["max_words"] == 900 and r["kinds"] == {"main": 1, "detail": 2, "vocab": 1, "inference": 1}
