"""Điểm ngữ pháp: bảng exercise_point, cột drill.point, file định nghĩa điểm, khối cấu hình."""
from src.config import load_settings
from src.db import connect, create_schema
from src.grammar.points import load_points, points_of
from tests.personal_helpers import make_db

GP = load_settings()["grammar_points"]


def test_exercise_point_table_and_drill_point_column(tmp_path):
    con = make_db(tmp_path)
    assert con.execute("SELECT name FROM sqlite_master WHERE name = 'exercise_point'").fetchone()
    assert "point" in {r[1] for r in con.execute("PRAGMA table_info(drill)")}
    old = connect(tmp_path / "old.db")
    old.execute("CREATE TABLE drill (id TEXT PRIMARY KEY, user_id TEXT NOT NULL, kc TEXT NOT NULL, status TEXT NOT NULL, "
                "step INTEGER NOT NULL DEFAULT 0, k INTEGER NOT NULL, seed INTEGER NOT NULL DEFAULT 0, "
                "pending_exercise_id INTEGER, reviewing INTEGER NOT NULL DEFAULT 0, hinted INTEGER NOT NULL DEFAULT 0)")
    old.commit()
    create_schema(old)
    create_schema(old)
    assert "point" in {r[1] for r in old.execute("PRAGMA table_info(drill)")}


def test_points_file_valid():
    d = load_points()
    pts = d["points"]
    assert len(pts) == 30 and len({p["id"] for p in pts}) == 30
    assert {p["kc"] for p in pts} == set(GP["kcs"])
    for p in pts:
        assert p["name_vi"] and p["rule_vi"] and isinstance(p["reviewed"], bool)
        assert len(p["examples"]) == 2 and all(e["wrong"] != e["right"] for e in p["examples"])
    assert len(d["uncountable"]) >= 25 and "information" in d["uncountable"]


def test_points_of_kc():
    assert [p["id"] for p in points_of("K5")] == ["art_the", "art_a_an", "art_a_vs_the", "art_other_det"]
    assert points_of("K2") == []


def test_settings_block():
    assert GP["min_attempts"] == 5 and GP["recent"] == 10 and GP["today_max"] == 4
