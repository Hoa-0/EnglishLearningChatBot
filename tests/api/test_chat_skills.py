"""API trợ lý (theo bài luyện / bài viết), kỹ năng của tôi, đồ thị kỹ năng."""
import json

from src.bkt.store import get_mastery, save_diagnosis
from src.config import load_edges
from tests.api.conftest import ESSAY, FIRST, h


def start(client, user="Lan"):
    client.post("/api/essays", json={"text": ESSAY, "prompt": "p"}, headers=h(user))
    client.post("/api/journey/stages", headers=h(user))
    return client.get("/api/journey/current", headers=h(user)).json()["question"]


def submit_wrong(client, q, user="Lan"):
    return client.post("/api/journey/submit", json={"exercise_id": q["exercise_id"], "answer": "nonsense"},
                       headers=h(user)).json()


def chat_get(client, **params):
    return client.get("/api/chat", params=params, headers=h())


def chat_post(client, **body):
    return client.post("/api/chat", json=body, headers=h())


def test_suggested_question_does_not_change_mastery(client, con):
    q = start(client)
    rv = submit_wrong(client, q)
    before = get_mastery(con, "Lan")
    g = chat_get(client, context="exercise", step=1).json()
    assert g["free_allowed"] is True and g["mode"] == "template" and len(g["suggestions"]) == 4
    sg = g["suggestions"][1]
    r = chat_post(client, context="exercise", step=1, question=sg["label"], intent=sg["intent"])
    assert r.status_code == 200
    msgs = r.json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant"] and msgs[1]["text"] and msgs[1]["source"] == "template"
    assert get_mastery(con, "Lan") == before
    assert len(chat_get(client, context="exercise", step=1).json()["messages"]) == 3   # giải thích + hỏi + đáp
    assert rv["step"] == 1


def test_free_question_only_after_submit(client):
    start(client)
    g = chat_get(client, context="exercise", step=1).json()
    assert g["free_allowed"] is False and g["suggestions"] == []
    r = chat_post(client, context="exercise", step=1, question="Tại sao?")
    assert r.status_code == 409 and r.json()["detail"]


def test_free_question_without_serve_answers_template(client):
    q = start(client)
    submit_wrong(client, q)
    r = chat_post(client, context="exercise", step=1, question="Giải thích thêm giúp tôi")
    assert r.status_code == 200 and "máy phục vụ" in r.json()["messages"][1]["text"]


def test_essay_chat_threads_by_essay(client, con):
    e1 = client.post("/api/essays", json={"text": ESSAY, "prompt": "p"}, headers=h()).json()["id"]
    g = chat_get(client, context="essay", essay_id=e1).json()
    assert g["messages"] == [] and g["free_allowed"] is True and g["suggestions"]
    sg = g["suggestions"][0]
    assert chat_post(client, context="essay", essay_id=e1, question=sg["label"], intent=sg["intent"]).status_code == 200
    assert len(chat_get(client, context="essay", essay_id=e1).json()["messages"]) == 2
    other, _ = save_diagnosis(con, "Minh", ESSAY, FIRST)
    assert chat_get(client, context="essay", essay_id=other).status_code == 404


def test_question_length_limits(client):
    q = start(client)
    submit_wrong(client, q)
    assert chat_post(client, context="exercise", step=1, question="   ").status_code == 422
    assert chat_post(client, context="exercise", step=1, question="x" * 501).status_code == 422
    assert chat_post(client, context="nowhere", step=1, question="hi").status_code == 422


def test_skills_grouped_by_criterion(client, con):
    q = start(client)
    submit_wrong(client, q)
    d = client.get("/api/skills", headers=h()).json()
    groups = d["groups"]
    assert len(groups) == 6 and sum(len(g["skills"]) for g in groups) == 14
    grammar = next(g for g in groups if g["criterion"] == "grammar")
    assert grammar["label"] == "Ngữ pháp" and {s["code"] for s in grammar["skills"]} == {"K3", "K4", "K5", "K13"}
    done = next(s for g in groups for s in g["skills"] if s["code"] == q["skill"]["code"])
    assert done["attempts"] == 1 and done["recent_accuracy"] == 0.0 and done["level_label"]
    untouched = next(s for g in groups for s in g["skills"] if s["code"] == "K12")
    assert untouched["attempts"] == 0 and untouched["recent_accuracy"] is None and untouched["recent_errors"] == []
    assert untouched["practice_available"] is True
    con.execute("DELETE FROM exercise WHERE kc = 'K12'")
    con.commit()
    k12 = next(s for g in client.get("/api/skills", headers=h()).json()["groups"] for s in g["skills"]
               if s["code"] == "K12")
    assert k12["practice_available"] is False


def test_skill_needs_three_correct_answers_to_show_mastered(client, con):
    client.post("/api/essays", json={"text": ESSAY, "prompt": "p"}, headers=h())
    con.execute("UPDATE mastery SET p = 0.9 WHERE user_id = 'Lan' AND kc = 'K12'")
    ex = con.execute("SELECT id FROM exercise WHERE kc = 'K12' LIMIT 1").fetchone()[0]

    def k12():
        skills = client.get("/api/skills", headers=h()).json()["groups"]
        me = client.get("/api/me", headers=h()).json()["mastery"]["K12"]
        return next(s for g in skills for s in g["skills"] if s["code"] == "K12"), me

    con.execute("INSERT INTO attempt(user_id, exercise_id, correct, hinted) VALUES ('Lan', ?, 1, 0)", (ex,))
    con.execute("INSERT INTO attempt(user_id, exercise_id, correct, hinted) VALUES ('Lan', ?, 1, 1)", (ex,))  # có gợi ý
    con.commit()
    card, me = k12()
    assert card["level_label"] == "Khá" and card["need_correct"] == 2 and me["label"] == "Khá"
    con.executemany("INSERT INTO attempt(user_id, exercise_id, correct, hinted) VALUES ('Lan', ?, 1, 0)", [(ex,)] * 2)
    con.commit()
    card, me = k12()
    assert card["level_label"] == "Vững" and "need_correct" not in card and me["label"] == "Vững"


def test_skills_recent_errors_from_latest_diag(client, con):
    diag = {"counts": {"K4": 1}, "edits": [{"sentence": 0, "type": "R:VERB:SVA", "orig": "go",
                                            "correction": "goes", "kc": "K4"}]}
    save_diagnosis(con, "Lan", ESSAY, FIRST, diag=diag)
    d = client.get("/api/skills", headers=h()).json()
    k4 = next(s for g in d["groups"] for s in g["skills"] if s["code"] == "K4")
    assert k4["recent_errors"] == [{"orig": "go", "correction": "goes"}]


def test_tech_graph_matches_edges_yaml(client):
    q = start(client)
    g = client.get("/api/tech/graph", headers=h()).json()
    assert len(g["nodes"]) == 14
    edges = load_edges()
    prereq = {(e["from"], e["to"]) for e in g["edges"] if e["kind"] == "prereq"}
    similar = {frozenset((e["from"], e["to"])) for e in g["edges"] if e["kind"] == "similar"}
    assert prereq == {tuple(e) for e in edges["prerequisite"]}
    assert similar == {frozenset(e) for e in edges["similar"]}
    nodes = {n["code"]: n for n in g["nodes"]}
    assert nodes["K4"]["goal"] is True and nodes["K12"]["goal"] is False
    assert nodes[q["skill"]["code"]]["current"] is True and nodes["K4"]["p"] is not None
