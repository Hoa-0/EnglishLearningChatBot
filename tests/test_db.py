from src.config import load_edges, load_kcs
from src.db import connect, create_schema, load_graph


def test_init_db(tmp_path):
    con = connect(tmp_path / "t.db")
    create_schema(con)
    load_graph(con, load_kcs(), load_edges())
    assert con.execute("SELECT COUNT(*) FROM kc").fetchone()[0] == 14
    assert con.execute("SELECT COUNT(*) FROM kc_edge").fetchone()[0] == 15
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"kc", "kc_edge", "exercise", "essay", "attempt", "mastery"} <= tables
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


def test_migrate_adds_essay_path_id(tmp_path):
    con = connect(tmp_path / "old.db")
    con.execute("CREATE TABLE essay (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, "
                "round INTEGER NOT NULL DEFAULT 1, prompt TEXT, text TEXT NOT NULL, word_count INTEGER, "
                "cohesion REAL, syntax REAL, vocabulary REAL, phraseology REAL, grammar REAL, conventions REAL, "
                "created_at TEXT NOT NULL DEFAULT (datetime('now')))")
    con.execute("INSERT INTO essay(user_id, text) VALUES ('u', 'cũ')")
    con.commit()
    create_schema(con)
    cols = {r[1] for r in con.execute("PRAGMA table_info(essay)")}
    assert "path_id" in cols
    assert con.execute("SELECT text, path_id FROM essay").fetchone()[:] == ("cũ", None)


def test_save_diagnosis_stores_path_id(tmp_path):
    from src.bkt.store import save_diagnosis
    from src.config import load_criteria
    con = connect(tmp_path / "t.db")
    create_schema(con)
    load_graph(con, load_kcs(), load_edges())
    con.execute("INSERT INTO path(id, user_id, status, step, k, seed, state) VALUES ('u-1','u','done',10,10,0,'{}')")
    con.commit()
    eid, _ = save_diagnosis(con, "u", "x " * 160, {c: 3.0 for c in load_criteria()}, init=False, path_id="u-1")
    assert con.execute("SELECT path_id FROM essay WHERE id = ?", (eid,)).fetchone()[0] == "u-1"


def test_attempt_drill_id_index(tmp_path):
    def indexed_cols(con):
        return {tuple(r[2] for r in con.execute(f"PRAGMA index_info({i[1]})"))
                for i in con.execute("PRAGMA index_list(attempt)")}
    con = connect(tmp_path / "new.db")
    create_schema(con)
    assert ("drill_id",) in indexed_cols(con)
    old = connect(tmp_path / "old.db")                 # DB cũ: attempt chưa có cột drill_id
    old.execute("CREATE TABLE attempt (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, "
                "exercise_id INTEGER NOT NULL, correct INTEGER NOT NULL, "
                "created_at TEXT NOT NULL DEFAULT (datetime('now')))")
    old.commit()
    create_schema(old)
    assert ("drill_id",) in indexed_cols(old)
