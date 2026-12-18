"""Khung API: thông tin chung, hồ sơ, đề bài."""
from urllib.parse import quote

from fastapi.testclient import TestClient

from src.bkt.store import save_diagnosis
from src.prompts import load_prompts
from tests.api.conftest import ESSAY, FIRST, h


def test_meta_lists_14_skills_and_ui_bands(client):
    r = client.get("/api/meta")
    assert r.status_code == 200
    d = r.json()
    assert len(d["kcs"]) == 14 and all(k["label"] and k["example_wrong"] for k in d["kcs"])
    assert len(d["criteria"]) == 6 and d["criteria"][4] == {"code": "grammar", "label": "Ngữ pháp"}
    assert d["ui"]["score_bands"] == [3.0, 3.75] and d["ui"]["mastery_bands"] == [0.4, 0.625, 0.75]
    assert d["serve"] == {"configured": False, "url": None}
    assert d["app"]["path_length"] == 10 and d["app"]["hint_weight"] == 0.5


def test_me_requires_user_header(client):
    r = client.get("/api/me")
    assert r.status_code == 401 and "hồ sơ" in r.json()["detail"]
    r = client.get("/api/me", headers={"X-User": "   "})
    assert r.status_code == 401


def test_me_vietnamese_name(client):
    r = client.get("/api/me", headers=h("Nguyễn Văn A"))
    assert r.status_code == 200
    d = r.json()
    assert d["user"] == "Nguyễn Văn A" and d["phase"] == "no_essay" and d["essay_count"] == 0
    assert d["stage"] is None and d["mastery"] == {}


def test_me_after_essay_has_mastery_levels(client, con):
    save_diagnosis(con, "Lan", ESSAY, FIRST, prompt="x")
    d = client.get("/api/me", headers=h()).json()
    assert d["phase"] == "ready" and d["essay_count"] == 1
    k4 = d["mastery"]["K4"]
    assert set(k4) == {"p", "level", "label"} and k4["label"]


def test_users_lists_profiles(client, con):
    save_diagnosis(con, "Lan", ESSAY, FIRST)
    save_diagnosis(con, "Nguyễn Văn A", ESSAY, FIRST)
    names = [u["name"] for u in client.get("/api/users").json()["users"]]
    assert sorted(names) == ["Lan", "Nguyễn Văn A"]


def test_missing_db_returns_503_and_does_not_create_file(tmp_path):
    from server.main import create_app
    missing = tmp_path / "nope.db"
    with TestClient(create_app(str(missing))) as c:
        r = c.get("/api/me", headers=h())
    assert r.status_code == 503 and "TLCN_DB" in r.json()["detail"]
    assert not missing.exists()


def test_db_without_bank_returns_503(tmp_path):
    from server.main import create_app
    from src.db import connect, create_schema
    p = tmp_path / "empty.db"
    con = connect(p)
    create_schema(con)
    con.close()
    with TestClient(create_app(str(p))) as c:
        r = c.get("/api/me", headers=h())
    assert r.status_code == 503 and "init_db.py" in r.json()["detail"]


def test_prompts_suggested_is_unused(client, con):
    prompts = load_prompts(29)
    save_diagnosis(con, "Lan", ESSAY, FIRST, prompt=prompts[0])
    d = client.get("/api/prompts", headers=h()).json()
    assert d["prompts"] == prompts and d["suggested"] == prompts[1] and d["instruction"]


def test_about_returns_sources(client):
    r = client.get("/api/about")                      # xem được khi chưa chọn hồ sơ
    assert r.status_code == 200
    d = r.json()
    assert "ELLIPSE" in d["sources_md"] and d["instruction"]


def test_meta_analysis_help_and_cefr_test(client, monkeypatch, tmp_path):
    import server.analysis as an
    monkeypatch.setattr(an, "CEFR_PATH", tmp_path / "missing.json")
    d = client.get("/api/meta").json()["analysis"]
    assert d["cefr_test"] is None and d["stats_help"]["mattr"] and d["drill_length"] == 5
    p = tmp_path / "m.json"
    p.write_text('{"mean": [0], "std": [1], "w": [0], "cuts": [0], "test": {"within_interval": 0.8, "n": 10, '
                 '"exact": 0.4}}', encoding="utf-8")
    monkeypatch.setattr(an, "CEFR_PATH", p)
    assert client.get("/api/meta").json()["analysis"]["cefr_test"]["exact"] == 0.4
