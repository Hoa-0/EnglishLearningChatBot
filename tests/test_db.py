from src.config import load_edges, load_kcs
from src.db import connect, create_schema, load_graph


def test_init_db(tmp_path):
    con = connect(tmp_path / "t.db")
    create_schema(con)
    load_graph(con, load_kcs(), load_edges())
    assert con.execute("SELECT COUNT(*) FROM kc").fetchone()[0] == 14
    assert con.execute("SELECT COUNT(*) FROM kc_edge").fetchone()[0] == 15
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"kc", "kc_edge", "exercise", "essay", "attempt", "mastery", "chat_session", "chat_message"} <= tables
    # chạy lại không nhân đôi dữ liệu
    load_graph(con, load_kcs(), load_edges())
    assert con.execute("SELECT COUNT(*) FROM kc_edge").fetchone()[0] == 15


def test_migrate_split_mastery_copies_parent_for_old_users(tmp_path):
    from src.db import migrate_split_mastery
    con = connect(tmp_path / "t.db")
    create_schema(con)
    load_graph(con, load_kcs(), load_edges())
    old = [k["code"] for k in load_kcs() if not k.get("split_from")]          # người dùng thời 12 KC
    con.executemany("INSERT INTO mastery(user_id, kc, p) VALUES ('u', ?, ?)",
                    [(k, 0.3 if k == "K4" else 0.7 if k == "K8" else 0.5) for k in old])
    con.commit()
    assert migrate_split_mastery(con, load_kcs()) == 2
    p = dict(con.execute("SELECT kc, p FROM mastery WHERE user_id = 'u'").fetchall())
    assert p["K13"] == 0.3 and p["K14"] == 0.7                             # K13 <- K4, K14 <- K8
    assert migrate_split_mastery(con, load_kcs()) == 0                     # chạy lại không thêm gì
