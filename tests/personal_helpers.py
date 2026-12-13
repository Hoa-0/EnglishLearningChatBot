"""Tiện ích dựng DB nhỏ cho các test cá nhân hóa (không phụ thuộc data/raw)."""
import json

from src.config import load_criteria, load_edges, load_kcs
from src.db import connect, create_schema, load_graph


def make_db(tmp_path, name="t.db"):
    con = connect(tmp_path / name)
    create_schema(con)
    load_graph(con, load_kcs(), load_edges())
    return con


def add_ex(con, kc="K4", type_="fix", difficulty=0.5, owner=None, prompt="She go to school every day.",
           answer="She goes to school every day.", options=None, source=None):
    cur = con.execute(
        "INSERT INTO exercise(kc, type, prompt, options, answer, difficulty, cefr, source, owner_user_id) "
        "VALUES (?,?,?,?,?,?,NULL,?,?)",
        (kc, type_, prompt, None if options is None else json.dumps(options), json.dumps(answer), difficulty,
         json.dumps(source or {"corpus": "test"}), owner))
    con.commit()
    return cur.lastrowid


def scores(v=3.0):
    return {c: v for c in load_criteria()}


def diagnose(con, user="u", v=3.0, mastery=None, diag=None, text="She go to school.", init=True, path_id=None):
    from src.bkt.store import save_diagnosis
    return save_diagnosis(con, user, text, scores(v), init=init, mastery=mastery, diag=diag, path_id=path_id)
