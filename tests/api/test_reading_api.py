"""API đọc hiểu: cấp, danh sách, chi tiết không lộ đáp án, nộp bài, kiểm dữ liệu, cô lập người dùng, tiến bộ."""
import json

import pytest

from src.reading.store import load_questions
from tests.api.conftest import h
from tests.vocab_helpers import load_words, reading

TEXT = "Tom lives near the sea. He walks his dog every day. He works at a bakery in town and makes bread."


@pytest.fixture
def rcon(con, tmp_path):
    load_words(con, readings=[reading("r1", "A2", TEXT, "Tom"), reading("r2", "A2", TEXT, "Thin"),
                              reading("r3", "B1", TEXT, "Ben")])
    rows = []
    for rid, n_ok in (("r1", 4), ("r2", 2), ("r3", 4)):
        qs = [{"kind": k, "question": f"{rid} {k}?", "options": ["w", "x", "y", "z"], "answer": 1,
               "evidence": f"ev {k}", "passed": i < n_ok} for i, k in enumerate(("main", "detail", "vocab", "inference"))]
        rows.append({"reading_id": rid, "cefr": "A2", "title": rid, "status": "ok", "questions": qs})
    p = tmp_path / "q.jsonl"
    p.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    load_questions(con, p)
    return con


def _answers(client, rid, user="Lan", right=True):
    d = client.get(f"/api/reading/passages/{rid}", headers=h(user)).json()
    keys = {r[0]: r[1] for r in pytest.rcon_keys}
    return {str(q["id"]): (keys[q["id"]] if right else (keys[q["id"]] + 1) % 4) for q in d["questions"]}


@pytest.fixture
def keys(rcon):
    pytest.rcon_keys = rcon.execute("SELECT id, answer FROM reading_question").fetchall()
    return pytest.rcon_keys


def test_levels_and_list_excludes_thin_passages(client, rcon):
    lv = client.get("/api/reading/levels", headers=h()).json()
    assert lv["default"] == "A2" and {"level": "A2", "passages": 1, "read": 0} in lv["levels"]
    items = client.get("/api/reading/passages?level=A2", headers=h()).json()
    assert [i["id"] for i in items["items"]] == ["r1"] and items["total"] == 1
    assert client.get("/api/reading/passages?level=C1", headers=h()).status_code == 400
    assert client.get("/api/reading/passages/r2", headers=h()).status_code == 404


def test_detail_hides_answers_and_evidence(client, rcon):
    d = client.get("/api/reading/passages/r1", headers=h()).json()
    assert d["title"] == "Tom" and d["text"] == TEXT and len(d["questions"]) == 4 and d["label"]
    blob = json.dumps(d["questions"])
    assert '"answer"' not in blob and "evidence" not in blob and "ev main" not in json.dumps(d)
    assert d["questions"][0]["kind_label"] and isinstance(d["hard_words"], list)


def test_submit_flow_and_mastery(client, rcon, keys):
    r = client.post("/api/reading/passages/r1/submit", json={"answers": _answers(client, "r1")}, headers=h())
    assert r.status_code == 200
    j = r.json()
    assert j["correct"] == 4 and all(x["evidence"] for x in j["results"]) and j["skills"][0]["label"]
    items = client.get("/api/reading/passages?level=A2", headers=h()).json()["items"]
    assert items[0]["last"] == {"correct": 4, "n": 4}


def test_submit_validation_422_no_rows(client, rcon, keys):
    a = _answers(client, "r1")
    a.pop(next(iter(a)))
    assert client.post("/api/reading/passages/r1/submit", json={"answers": a}, headers=h()).status_code == 422
    assert client.post("/api/reading/passages/r1/submit", json={"answers": {"x": 1}}, headers=h()).status_code == 422
    assert client.post("/api/reading/passages/r2/submit", json={"answers": {}}, headers=h()).status_code == 404
    assert rcon.execute("SELECT COUNT(*) FROM reading_attempt").fetchone()[0] == 0


def test_other_user_isolated(client, rcon, keys):
    client.post("/api/reading/passages/r1/submit", json={"answers": _answers(client, "r1")}, headers=h())
    items = client.get("/api/reading/passages?level=A2", headers=h("Minh")).json()["items"]
    assert items[0]["last"] is None


def test_progress_has_reading(client, rcon, keys):
    client.post("/api/reading/passages/r1/submit", json={"answers": _answers(client, "r1")}, headers=h())
    p = client.get("/api/progress", headers=h()).json()["reading"]
    assert p["read"] == 1 and p["by_level"] == {"A2": 1} and len(p["skills"]) == 4


def test_progress_marks_reading_skills_unpractised_until_first_passage(client, rcon, keys):
    before = client.get("/api/progress", headers=h()).json()["reading"]["skills"]
    assert [s["practiced"] for s in before] == [False] * 4
    client.post("/api/reading/passages/r1/submit", json={"answers": _answers(client, "r1")}, headers=h())
    after = client.get("/api/progress", headers=h()).json()["reading"]["skills"]
    assert all(s["practiced"] for s in after)
