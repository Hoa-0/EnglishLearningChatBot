"""API luyện thêm theo kỹ năng: mở lượt, câu hỏi (ẩn đáp án), gợi ý, nộp, giải thích sau khi nộp, tổng kết."""
from tests.api.conftest import ESSAY, h
from tests.api.test_api_journey import key_of, setup_stage


def write_essay(client, user="Lan"):
    assert client.post("/api/essays", json={"text": ESSAY, "prompt": "p"}, headers=h(user)).status_code == 201


def start(client, kc="K5", user="Lan"):
    return client.post("/api/drills", json={"kc": kc}, headers=h(user))


def current(client, user="Lan"):
    return client.get("/api/drills/current", headers=h(user)).json()


def submit(client, ex_id, answer, user="Lan"):
    return client.post("/api/drills/submit", json={"exercise_id": ex_id, "answer": answer}, headers=h(user))


def test_no_drill_mode_none(client):
    write_essay(client)
    assert current(client)["mode"] == "none"


def test_start_and_question_hides_answer(client):
    write_essay(client)
    r = start(client)
    assert r.status_code == 201 and r.json()["drill"]["kc"] == "K5"
    raw = client.get("/api/drills/current", headers=h())
    assert "Right K" not in raw.text
    d = raw.json()
    assert d["mode"] == "question" and d["kc"] == "K5" and d["skill"]["code"] == "K5"
    assert d["progress"] == {"step": 0, "k": 5}
    q = d["question"]
    assert q["step"] == 1 and q["prompt"].startswith("wrong K5") and "answer" not in q and "key" not in q


def test_start_unknown_kc_422_and_no_exercises_409(client, con):
    con.execute("DELETE FROM exercise WHERE kc = 'K12'")             # trước khi kho được nạp vào bộ nhớ
    con.commit()
    write_essay(client)
    assert start(client, kc="K99").status_code == 422
    r = start(client, kc="K12")
    assert r.status_code == 409 and "chưa có bài" in r.json()["detail"]


def test_start_without_essay_409(client):
    assert start(client).status_code == 409


def test_second_start_returns_open_drill(client):
    write_essay(client)
    start(client, "K5")
    r = start(client, "K3")
    assert r.status_code == 201 and r.json()["drill"]["kc"] == "K5"


def test_submit_review_has_explanation_and_updates_mastery(client, con):
    write_essay(client)
    start(client)
    q = current(client)["question"]
    r = submit(client, q["exercise_id"], "nonsense")
    assert r.status_code == 200
    rv = r.json()
    assert rv["correct"] is False and rv["key"].startswith("Right K5") and "Quy tắc" in rv["explain"]
    assert rv["mastery"]["before"] != rv["mastery"]["after"] and "suggestions" not in rv
    row = con.execute("SELECT drill_id, path_id FROM attempt").fetchone()
    assert row["drill_id"] and row["path_id"] is None
    assert con.execute("SELECT COUNT(*) FROM chat").fetchone()[0] == 0          # luyện thêm không ghi bảng chat
    assert current(client)["mode"] == "review"


def test_duplicate_submit_409(client, con):
    write_essay(client)
    start(client)
    q = current(client)["question"]
    assert submit(client, q["exercise_id"], key_of(con, q["exercise_id"])).status_code == 200
    assert submit(client, q["exercise_id"], "x").status_code == 409
    assert con.execute("SELECT COUNT(*) FROM attempt").fetchone()[0] == 1


def test_wrong_exercise_id_409(client):
    write_essay(client)
    start(client)
    q = current(client)["question"]
    assert submit(client, q["exercise_id"] + 100000, "x").status_code == 409


def test_hint_marks_hinted(client):
    write_essay(client)
    start(client)
    q = current(client)["question"]
    r = client.post("/api/drills/hint", json={"exercise_id": q["exercise_id"]}, headers=h())
    assert r.status_code == 200 and r.json()["text"]
    assert current(client)["question"]["hinted"] is True
    rv = submit(client, q["exercise_id"], "x").json()
    assert rv["hinted"] is True


def test_full_drill_then_done_summary(client, con):
    write_essay(client)
    start(client)
    for i in range(5):
        q = current(client)["question"]
        rv = submit(client, q["exercise_id"], key_of(con, q["exercise_id"]) if i < 3 else "x").json()
        assert rv["is_last"] == (i == 4)
        assert client.post("/api/drills/next", headers=h()).status_code == 200
    d = current(client)
    assert d["mode"] == "done" and d["question"] is None
    s = d["summary"]
    assert s["n"] == 5 and s["correct"] == 3 and s["level_before"]["label"] and s["level_after"]["label"]
    assert start(client, "K3").json()["drill"]["kc"] == "K3"                       # lượt mới sau khi xong


def test_drill_mid_stage_keeps_journey_phase(client, con):
    setup_stage(client)
    assert client.get("/api/journey", headers=h()).json()["phase"] == "practice"
    start(client, "K7")
    q = current(client)["question"]
    submit(client, q["exercise_id"], "x")
    j = client.get("/api/journey", headers=h()).json()
    assert j["phase"] == "practice" and j["stages"][0]["steps"] == []
    assert client.get("/api/journey/current", headers=h()).json()["mode"] == "question"


def test_drills_are_per_user(client):
    write_essay(client)
    write_essay(client, "Minh")
    start(client, "K5")
    assert current(client, "Minh")["mode"] == "none"
