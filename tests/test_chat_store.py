"""Lưu trữ trợ lý đa lượt: phiên trò chuyện, meta tin nhắn, trí nhớ, migration bảng chat."""
import sqlite3

from src.chat import store
from src.config import load_edges, load_kcs
from src.db import connect, create_schema, load_graph


def _con(tmp_path):
    c = connect(tmp_path / "t.db")
    create_schema(c)
    load_graph(c, load_kcs(), load_edges())
    return c


def test_session_roundtrip(tmp_path):
    con = _con(tmp_path)
    a = store.create_session(con, "Lan")
    b = store.create_session(con, "Lan")
    con.execute("UPDATE chat_session SET updated_at = '2000-01-01' WHERE id = ?", (a,))
    con.commit()
    assert [s["id"] for s in store.list_sessions(con, "Lan")] == [b, a]
    assert store.get_session(con, "Lan", a)["title"] is None
    assert store.get_session(con, "Minh", a) is None
    store.touch_session(con, a, "x" * 100 + "\ndòng hai", 72)
    assert store.get_session(con, "Lan", a)["title"] == "x" * 72
    store.touch_session(con, a, "câu khác", 72)                       # tiêu đề đã có thì giữ
    assert store.get_session(con, "Lan", a)["title"] == "x" * 72
    assert [s["id"] for s in store.list_sessions(con, "Lan")][0] == a  # vừa cập nhật lên đầu


def test_thread_filters_session(tmp_path):
    con = _con(tmp_path)
    s1, s2 = store.create_session(con, "Lan"), store.create_session(con, "Lan")
    store.add_message(con, "Lan", "tutor", "user", "free", "một", session_id=s1)
    store.add_message(con, "Lan", "tutor", "user", "free", "hai", session_id=s2)
    store.add_message(con, "Lan", "path", "user", "free", "ba", path_id="p1", step=1)
    assert [m["text"] for m in store.thread(con, "Lan", "tutor", session_id=s1)] == ["một"]
    assert [m["text"] for m in store.thread(con, "Lan", "path", path_id="p1", step=1)] == ["ba"]


def test_meta_roundtrip(tmp_path):
    con = _con(tmp_path)
    store.add_message(con, "Lan", "diagnose", "assistant", "free", "x", source="llm", essay_id=None,
                      meta={"intent": "knowledge", "sources": [{"label": "Kỹ năng: Mạo từ", "url": None}]})
    store.add_message(con, "Lan", "diagnose", "user", "free", "y")
    msgs = store.thread(con, "Lan", "diagnose")
    assert msgs[0]["meta"]["sources"][0]["label"] == "Kỹ năng: Mạo từ" and msgs[1]["meta"] is None


def test_memory_roundtrip(tmp_path):
    con = _con(tmp_path)
    assert store.get_memory(con, "essay:1") == {"summary": None, "summary_upto": None, "focus": None}
    store.save_memory(con, "Lan", "essay:1", focus={"n": 2})
    store.save_memory(con, "Lan", "essay:1", summary="- đã bàn lỗi 2", summary_upto=10)
    m = store.get_memory(con, "essay:1")
    assert m == {"summary": "- đã bàn lỗi 2", "summary_upto": 10, "focus": {"n": 2}}


def test_thread_key_formats():
    assert store.thread_key("path", path_id="p1", step=3) == "path:p1:3"
    assert store.thread_key("diagnose", essay_id=7) == "essay:7"
    assert store.thread_key("rewrite", essay_id=7) == "essay:7"
    assert store.thread_key("tutor", session_id="abc") == "tutor:abc"


OLD_CHAT = """CREATE TABLE chat (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     TEXT NOT NULL,
    page        TEXT NOT NULL CHECK (page IN ('diagnose','path','rewrite')),
    path_id     TEXT, step INTEGER, exercise_id INTEGER, essay_id INTEGER,
    role        TEXT NOT NULL CHECK (role IN ('user','assistant')),
    kind        TEXT NOT NULL CHECK (kind IN ('explain','hint','free')),
    source      TEXT CHECK (source IN ('llm','template')),
    text        TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')))"""


def test_migration_rebuilds_old_chat_table(tmp_path):
    raw = sqlite3.connect(tmp_path / "old.db")
    raw.execute(OLD_CHAT)
    raw.execute("INSERT INTO chat(user_id, page, path_id, step, role, kind, text) "
                "VALUES ('Lan','path','p1',1,'user','free','cũ')")
    raw.commit()
    raw.close()
    con = connect(tmp_path / "old.db")
    create_schema(con)
    cols = {r[1] for r in con.execute("PRAGMA table_info(chat)")}
    assert {"session_id", "meta", "edit_index"} <= cols
    assert [m["text"] for m in store.thread(con, "Lan", "path", path_id="p1", step=1)] == ["cũ"]
    store.add_message(con, "Lan", "tutor", "user", "free", "mới", session_id="s")   # CHECK mới nhận 'tutor'
    create_schema(con)                                                                # chạy lại không hỏng
    assert len(store.thread(con, "Lan", "tutor", session_id="s")) == 1


def test_migration_recovers_from_leftover_chat_new(tmp_path):
    raw = sqlite3.connect(tmp_path / "old2.db")
    raw.execute(OLD_CHAT)
    raw.execute("CREATE TABLE chat_new (id INTEGER)")              # lần migration trước bị ngắt giữa chừng
    raw.commit()
    raw.close()
    con = connect(tmp_path / "old2.db")
    create_schema(con)
    assert "session_id" in {r[1] for r in con.execute("PRAGMA table_info(chat)")}
