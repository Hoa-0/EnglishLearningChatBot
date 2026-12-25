"""API cá nhân hóa: bài kiểm tra đầu vào, lượt ôn, sổ lỗi, tiến bộ."""
import json
from datetime import datetime

from conftest import ESSAY, h
from src import clock


def essay(client, user="Lan"):
    r = client.post("/api/essays", json={"text": ESSAY, "prompt": "p"}, headers=h(user))
    assert r.status_code == 201
    return r.json()


def key_of(con, ex_id):
    return json.loads(con.execute("SELECT answer FROM exercise WHERE id = ?", (ex_id,)).fetchone()[0])


def run_quiz(client, con, path, answer=lambda con, q: key_of(con, q["exercise_id"])):
    n = 0
    while True:
        cur = client.get(f"/api/{path}/current", headers=h()).json()
        if cur["mode"] != "question":
            return cur, n
        q = cur["question"]
        assert "answer" not in q
        r = client.post(f"/api/{path}/submit", json={"exercise_id": q["exercise_id"], "answer": answer(con, q)},
                        headers=h())
        assert r.status_code == 200 and "correct" in r.json()
        assert client.post(f"/api/{path}/next", headers=h()).status_code == 200
        n += 1


def test_placement_flow_end_to_end(client, con):
    r = essay(client)
    assert r["placement_invite"] is True
    assert client.get("/api/me", headers=h()).json()["placement"] == "none"
    assert client.post("/api/placement/start", headers=h()).status_code == 201
    assert client.post("/api/placement/start", headers=h()).status_code == 201       # bấm hai lần: cùng lượt
    assert con.execute("SELECT COUNT(*) FROM quiz").fetchone()[0] == 1
    cur, n = run_quiz(client, con, "placement")
    assert n == 16 and cur["mode"] == "done"
    s = cur["summary"]
    assert s["correct"] == 16 and s["level"]["low"] and len(s["changed"]) == 3 and s["changed"][0]["label"]
    assert client.get("/api/me", headers=h()).json()["placement"] == "done"
    assert client.post("/api/placement/start", headers=h()).status_code == 409


def test_placement_skip_then_start_later(client):
    essay(client)
    assert client.post("/api/placement/skip", headers=h()).status_code == 200
    assert client.get("/api/me", headers=h()).json()["placement"] == "skipped"
    assert client.post("/api/placement/start", headers=h()).status_code == 201


def test_placement_409_without_essay(client):
    r = client.post("/api/placement/start", headers=h())
    assert r.status_code == 409 and "bài viết" in r.json()["detail"]


def test_review_status_and_flow(client, con):
    essay(client)
    assert client.get("/api/review/status", headers=h()).json() == {"due": [], "next_on": None}
    assert client.post("/api/review/start", headers=h()).status_code == 409
    con.execute("INSERT INTO review_box(user_id, kc, box, due_on) VALUES ('Lan', 'K4', 1, '2026-05-02')")
    con.commit()
    with clock.frozen(datetime(2026, 5, 2, 9)):
        st = client.get("/api/review/status", headers=h()).json()
        assert [d["kc"] for d in st["due"]] == ["K4"] and st["due"][0]["label"]
        assert client.get("/api/me", headers=h()).json()["review_due"] == 1
        assert client.post("/api/review/start", headers=h()).status_code == 201
        cur, n = run_quiz(client, con, "review")
        assert n == 2 and cur["mode"] == "done"
        assert con.execute("SELECT box, due_on FROM review_box WHERE kc = 'K4'").fetchone()[:] == (2, "2026-05-05")
        assert client.get("/api/review/status", headers=h()).json()["next_on"] == "2026-05-05"


def test_mistakes_filters(client, con):
    essay(client)
    client.post("/api/placement/start", headers=h())
    run_quiz(client, con, "placement", answer=lambda con, q: "sai")
    r = client.get("/api/mistakes", headers=h()).json()
    assert r["total"] == 16 and len(r["items"]) == 16 and sum(r["counts_7d"].values()) == 16
    assert r["items"][0]["label"] and r["items"][0]["source"] == "exercise"
    assert "K4" in r["practice_kcs"]
    k4 = client.get("/api/mistakes", params={"kc": "K4"}, headers=h()).json()
    assert all(i["kc"] == "K4" for i in k4["items"]) and k4["items"]
    assert client.get("/api/mistakes", params={"source": "essay"}, headers=h()).json()["items"] == []


def test_progress_matches_db(client, con):
    essay(client)
    client.post("/api/placement/start", headers=h())
    run_quiz(client, con, "placement")
    p = client.get("/api/progress", headers=h()).json()
    assert len(p["essays"]) == 1 and p["essays"][0]["errors_per_100"] is None       # không có chẩn đoán Qwen
    n_hist = con.execute("SELECT COUNT(*) FROM mastery_history WHERE user_id = 'Lan'").fetchone()[0]
    assert sum(len(v) for v in p["mastery"].values()) == n_hist
    assert p["summary"]["attempts"] == 16 and p["summary"]["days_active"] == 1
    assert p["profile"]["grammar"]["level_low"]
    theta, need = 0.75, 3                                     # vững: >= θ VÀ đủ 3 câu đúng không gợi ý
    mastered = {r[0] for r in con.execute(
        "SELECT m.kc FROM mastery m WHERE m.user_id = 'Lan' AND m.p >= ? AND (SELECT COUNT(*) FROM attempt a "
        "JOIN exercise e ON e.id = a.exercise_id WHERE a.user_id = 'Lan' AND e.kc = m.kc AND a.correct = 1 "
        "AND a.hinted = 0) >= ?", (theta, need))}
    assert set(p["summary"]["mastered"]) == mastered
