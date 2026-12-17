"""API điểm ngữ pháp và "Hôm nay nên làm"."""
from datetime import datetime, timedelta

import pytest

from src import clock
from src.bkt.store import save_diagnosis
from src.config import load_criteria, load_settings
from src.personal import review
from src.vocab import cards
from tests.api.conftest import h
from tests.vocab_helpers import load_words

CRIT = load_criteria()
D0 = datetime(2026, 12, 20, 9, 0)


def _diag(con, user="Lan"):
    save_diagnosis(con, user, "text " * 160, dict(zip(CRIT, [3.5, 3.5, 3.5, 3.5, 2.5, 3.5])), prompt="p")


@pytest.fixture
def pcon(con):
    ids = [r[0] for r in con.execute("SELECT id FROM exercise WHERE kc = 'K5' ORDER BY id LIMIT 12")]
    con.executemany("INSERT INTO exercise_point VALUES (?, 'K5', ?)",
                    [(i, "art_the" if n < 8 else "art_a_an") for n, i in enumerate(ids)])
    con.commit()
    return con


def test_points_list_shape_and_hidden_rule(client, pcon):
    _diag(pcon)
    d = client.get("/api/grammar/points", headers=h()).json()
    assert [k["kc"] for k in d["kcs"]] == load_settings()["grammar_points"]["kcs"]
    k5 = next(k for k in d["kcs"] if k["kc"] == "K5")
    the = next(p for p in k5["points"] if p["id"] == "art_the")
    assert the["exercises"] == 8 and the["n"] == 0 and the["reviewed"] is True and "rule_vi" not in the
    assert k5["mastery"] is not None and k5["label"]
    assert set(d["other_kcs"]) <= {"K1", "K2", "K7", "K11", "K12"}


def test_point_detail_404_and_hidden(client, pcon, monkeypatch):
    assert client.get("/api/grammar/points/nope", headers=h()).status_code == 404
    p = client.get("/api/grammar/points/art_the", headers=h()).json()
    assert p["name_vi"] and p["rule_vi"] and p["examples"] and p["exercises"] == 8
    from server.routers import grammar_points as gpr
    real = gpr.points_by_id()
    monkeypatch.setattr(gpr, "points_by_id", lambda: {**real, "art_the": {**real["art_the"], "reviewed": False}})
    p = client.get("/api/grammar/points/art_the", headers=h()).json()
    assert p["reviewed"] is False and "rule_vi" not in p and "examples" not in p


def test_points_page_with_empty_exercise_point(client, con):
    _diag(con)
    d = client.get("/api/grammar/points", headers=h()).json()
    assert all(p["exercises"] == 0 for k in d["kcs"] for p in k["points"])
    r = client.post("/api/grammar/points/art_the/practice", headers=h())
    assert r.status_code == 409 and "chưa có bài" in r.json()["detail"]


def test_practice_starts_point_drill_and_resume(client, pcon):
    _diag(pcon)
    r = client.post("/api/grammar/points/art_the/practice", headers=h())
    assert r.status_code == 201
    j = r.json()
    assert j["resumed"] is False and j["drill"]["point"] == "art_the" and j["drill"]["kc"] == "K5"
    r2 = client.post("/api/grammar/points/art_a_an/practice", headers=h()).json()
    assert r2["resumed"] is True and r2["drill"]["id"] == j["drill"]["id"]
    assert client.post("/api/grammar/points/zzz/practice", headers=h()).status_code == 404


def test_drill_payload_has_point_name(client, pcon):
    _diag(pcon)
    client.post("/api/grammar/points/art_the/practice", headers=h())
    cur = client.get("/api/drills/current", headers=h()).json()
    assert cur["point"] == "art_the" and cur["point_name"] == 'Dùng hay bỏ "the"'


def test_today_new_user_first_essay(client, con):
    items = client.get("/api/today", headers=h("Mới")).json()["items"]
    assert [i["kind"] for i in items] == ["first_essay"] and items[0]["to"] == "/onboarding/write"


def test_today_order_and_max(client, pcon):
    load_words(pcon)
    iv = load_settings()["personal"]["review"]["intervals_days"]
    with clock.frozen(D0):
        _diag(pcon)
        pcon.execute("INSERT INTO review_box(user_id, kc, box, due_on) VALUES ('Lan', 'K3', 1, ?)", (D0.date().isoformat(),))
        pcon.commit()
        cards.introduce(pcon, "Lan", "car", iv)
    with clock.frozen(D0 + timedelta(days=1)):
        items = client.get("/api/today", headers=h()).json()["items"]
    assert [i["kind"] for i in items] == ["placement", "review", "words", "grammar_point"]
    assert items[3]["to"].startswith("/grammar/point/")


def test_today_isolated_per_user(client, pcon):
    with clock.frozen(D0):
        _diag(pcon)
        pcon.execute("INSERT INTO review_box(user_id, kc, box, due_on) VALUES ('Lan', 'K3', 1, ?)", (D0.date().isoformat(),))
        pcon.commit()
        _diag(pcon, "Minh")
        kinds = [i["kind"] for i in client.get("/api/today", headers=h("Minh")).json()["items"]]
    assert "review" not in kinds
