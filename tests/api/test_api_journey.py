"""API hành trình: mở chặng, bài hiện tại (ẩn đáp án), gợi ý, nộp, sang bài sau, hết chặng."""
import json

import pytest

from server.deps import get_bot
from src.chat.bot import ChatBot
from tests.api.conftest import ESSAY, h


def setup_stage(client, user="Lan"):
    assert client.post("/api/essays", json={"text": ESSAY, "prompt": "p"}, headers=h(user)).status_code == 201
    r = client.post("/api/journey/stages", headers=h(user))
    assert r.status_code == 201
    return r.json()["stage"]


def current(client, user="Lan"):
    return client.get("/api/journey/current", headers=h(user)).json()


def key_of(con, exercise_id):
    return json.loads(con.execute("SELECT answer FROM exercise WHERE id = ?", (exercise_id,)).fetchone()[0])


def submit(client, ex_id, answer, user="Lan"):
    return client.post("/api/journey/submit", json={"exercise_id": ex_id, "answer": answer}, headers=h(user))


def n_attempts(con):
    return con.execute("SELECT COUNT(*) FROM attempt").fetchone()[0]


def test_start_stage_summary(client):
    st = setup_stage(client)
    assert st["index"] == 1 and st["status"] == "active" and st["k"] == 10 and st["steps"] == []
    assert {s["code"] for s in st["goal_skills"]} == {"K3", "K4", "K5", "K13"}
    assert client.post("/api/journey/stages", headers=h()).status_code == 409


def test_question_hides_answer(client):
    setup_stage(client)
    r = client.get("/api/journey/current", headers=h())
    assert "Right K" not in r.text
    d = r.json()
    q = d["question"]
    assert d["mode"] == "question" and d["review"] is None and d["progress"] == {"step": 0, "k": 10}
    assert q["step"] == 1 and q["type"] == "fix" and q["type_label"] == "Sửa lại câu cho đúng"
    assert q["prompt"].startswith("wrong K") and q["skill"]["label"] and not q["hinted"]
    assert "Write & Improve" in q["source_label"]
    assert q["tech"]["kc"] == q["skill"]["code"] and q["tech"]["reason"] and q["tech"]["policy"] == "knowlp_g"
    assert "answer" not in q and "key" not in q


def test_wrong_submit_explains_and_reviews(client, con):
    setup_stage(client)
    q = current(client)["question"]
    r = submit(client, q["exercise_id"], "nonsense")
    assert r.status_code == 200
    rv = r.json()
    assert rv["correct"] is False and rv["your_answer"] == "nonsense" and rv["key"].startswith("Right K")
    assert rv["mastery"]["change"] in ("up", "down", "same") and "delta" in rv["mastery"]
    assert rv["suggestions"] and rv["is_last"] is False
    d = current(client)
    assert d["mode"] == "review" and d["review"]["step"] == 1
    explains = [m for m in d["chat"] if m["kind"] == "explain"]
    assert len(explains) == 1 and explains[0]["source"] == "template"
    assert rv["key"] in explains[0]["text"]                          # câu mẫu nêu đáp án đúng


def test_hint_halves_update(client, con, scores_queue):
    scores_queue[:] = [scores_queue[0]]                              # hai người cùng điểm -> cùng mastery ban đầu
    deltas = {}
    for user, use_hint in (("A", True), ("B", False)):
        setup_stage(client, user)
        q = current(client, user)["question"]
        if use_hint:
            r = client.post("/api/journey/hint", json={"exercise_id": q["exercise_id"]}, headers=h(user))
            assert r.status_code == 200 and r.json()["text"] and r.json()["source"] == "template"
            assert current(client, user)["question"]["hinted"] is True
        rv = submit(client, q["exercise_id"], "nonsense", user).json()
        assert rv["hinted"] is use_hint
        deltas[user] = rv["mastery"]["after"] - rv["mastery"]["before"]
    assert deltas["A"] / deltas["B"] == pytest.approx(0.5, abs=1e-9)


def test_hint_wrong_exercise_conflicts(client):
    setup_stage(client)
    q = current(client)["question"]
    assert client.post("/api/journey/hint", json={"exercise_id": q["exercise_id"] + 99999},
                       headers=h()).status_code == 409


def test_double_submit_rejected(client, con):
    setup_stage(client)
    q = current(client)["question"]
    assert submit(client, q["exercise_id"], "nonsense").status_code == 200
    n = n_attempts(con)
    r = submit(client, q["exercise_id"], "nonsense")
    assert r.status_code == 409 and r.json()["detail"]
    assert n_attempts(con) == n


def test_reload_keeps_review(client):
    setup_stage(client)
    q = current(client)["question"]
    submit(client, q["exercise_id"], "nonsense")
    a, b = current(client), current(client)
    assert a["mode"] == b["mode"] == "review" and a["review"]["step"] == b["review"]["step"] == 1


def test_next_then_new_question(client, con):
    setup_stage(client)
    q = current(client)["question"]
    submit(client, q["exercise_id"], key_of(con, q["exercise_id"]))
    assert client.post("/api/journey/next", headers=h()).json() == {"mode": "question"}
    d = current(client)
    assert d["mode"] == "question" and d["question"]["step"] == 2 and d["progress"]["step"] == 1


def test_stage_done_mode_after_last(client, con):
    setup_stage(client)
    for i in range(10):
        q = current(client)["question"]
        rv = submit(client, q["exercise_id"], key_of(con, q["exercise_id"])).json()
        assert rv["correct"] and rv["is_last"] is (i == 9)
        client.post("/api/journey/next", headers=h())
    d = current(client)
    assert d["mode"] == "stage_done" and d["question"] is None
    assert client.get("/api/me", headers=h()).json()["phase"] == "checkpoint_due"
    j = client.get("/api/journey", headers=h()).json()
    assert j["phase"] == "checkpoint_due" and len(j["stages"][0]["steps"]) == 10
    assert j["stages"][0]["checkpoint"] is None and j["stages"][0]["steps"][0]["label"]


def test_journey_checkpoint_after_essay(client, con):
    setup_stage(client)
    for _ in range(10):
        q = current(client)["question"]
        submit(client, q["exercise_id"], key_of(con, q["exercise_id"]))
        client.post("/api/journey/next", headers=h())
    client.post("/api/essays", json={"text": ESSAY, "prompt": "p2"}, headers=h())
    cp = client.get("/api/journey", headers=h()).json()["stages"][0]["checkpoint"]
    assert cp["before"]["grammar"] == 2.5 and cp["after"]["grammar"] == 2.9 and cp["essay_id"]


def test_bot_failure_does_not_break_submit(client, app):
    def broken(msgs, max_new_tokens=320):
        raise ConnectionError("máy phục vụ mất kết nối")
    app.dependency_overrides[get_bot] = lambda: ChatBot(broken, {"chat": {}})
    setup_stage(client)
    q = current(client)["question"]
    r = submit(client, q["exercise_id"], "nonsense")
    assert r.status_code == 200
    ex = [m for m in current(client)["chat"] if m["kind"] == "explain"]
    assert len(ex) == 1 and ex[0]["source"] == "template" and ex[0]["text"]


def test_current_without_stage(client):
    client.post("/api/essays", json={"text": ESSAY, "prompt": "p"}, headers=h())
    assert current(client)["mode"] == "none"


def test_reload_keeps_pending_question(client):
    setup_stage(client)
    a, b = current(client)["question"], current(client)["question"]
    assert a["exercise_id"] == b["exercise_id"] and a["step"] == b["step"] == 1


def test_new_user_endpoints_ok(client):
    """Người dùng mới (chưa viết bài): mọi trang đọc dữ liệu đều trả 200, không lỗi."""
    for path in ("/api/me", "/api/journey", "/api/journey/current", "/api/skills", "/api/essays",
                 "/api/prompts", "/api/tech/graph", "/api/meta", "/api/about"):
        r = client.get(path, headers=h("Người mới"))
        assert r.status_code == 200, path
    assert client.get("/api/journey/current", headers=h("Người mới")).json()["mode"] == "none"


def test_review_keeps_source_and_uses_grammar_point_rule(client, con):
    from src.grammar.points import points_of
    setup_stage(client)
    q = current(client)["question"]
    kc = q["skill"]["code"]
    point = next(p for p in points_of(kc) if p.get("reviewed"))
    con.execute("INSERT INTO exercise_point(exercise_id, kc, point) VALUES (?,?,?)", (q["exercise_id"], kc, point["id"]))
    con.commit()
    rv = submit(client, q["exercise_id"], "nonsense").json()
    assert "Write & Improve" in rv["source_label"]
    explain = [m for m in current(client)["chat"] if m["kind"] == "explain"][0]["text"]
    assert f"Quy tắc — {point['name_vi']}: {point['rule_vi']}" in explain
