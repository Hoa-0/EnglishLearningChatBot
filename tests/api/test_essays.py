"""API bài viết: nộp bài chẩn đoán / bài kiểm tra, kết quả, lịch sử."""
from types import SimpleNamespace

import pytest

from server.deps import get_serve
from src import journey
from src.bank.answers import right_answer
from src.bkt.store import get_mastery, save_diagnosis
from tests.api.conftest import ESSAY, FIRST, SECOND, h


def post(client, text=ESSAY, prompt="Distance learning", user="Lan"):
    return client.post("/api/essays", json={"text": text, "prompt": prompt}, headers=h(user))


def finish_stage(con, user="Lan"):
    s = journey.start_stage(con, user)
    while (cur := s.current()) is not None:
        s.submit(right_answer(cur["exercise"]))
        s.next()
    return s


def test_first_essay_diagnostic_sets_mastery(client):
    r = post(client)
    assert r.status_code == 201
    d = r.json()
    assert d["kind"] == "diagnostic" and d["goal_criteria"] == ["grammar"] and d["sentences"] is None
    assert d["scores"]["grammar"] == {"value": 2.5, "label": "Cần luyện", "level": 0}
    assert d["scores"]["cohesion"]["label"] == "Khá"
    assert {k["code"] for k in d["goal_kcs"]} == {"K3", "K4", "K5", "K13"}
    assert all("errors" in k and k["label"] for k in d["goal_kcs"])
    assert "Ngữ pháp" in d["summary"] and d["serve_error"] is None and d["compare"] is None
    assert d["tech"]["scores_raw"]["grammar"] == 2.5 and d["tech"]["threshold"] == 3.0
    assert d["tech"]["error_margin"] == 0.47 and d["tech"]["diag"] is None
    me = client.get("/api/me", headers=h()).json()
    assert me["phase"] == "ready" and me["mastery"]["K4"]["p"] == pytest.approx(0.375)


@pytest.mark.parametrize("text", ["", "   ", " ".join(["w"] * 149), " ".join(["w"] * 1001)])
def test_essay_word_limits(client, con, text):
    r = post(client, text=text)
    assert r.status_code == 422 and "từ" in r.json()["detail"]
    assert con.execute("SELECT COUNT(*) FROM essay").fetchone()[0] == 0


def test_checkpoint_after_stage_compares(client, con):
    assert post(client).status_code == 201
    finish_stage(con)
    before = get_mastery(con, "Lan")
    r = post(client, prompt="Career commitment")
    assert r.status_code == 201
    d = r.json()
    assert d["kind"] == "checkpoint"
    assert d["compare"]["before"]["grammar"] == 2.5 and d["compare"]["after"]["grammar"] == 2.9
    assert d["compare"]["e_p"] == pytest.approx(0.4 / 2.5)
    assert get_mastery(con, "Lan") == before
    assert client.get("/api/me", headers=h()).json()["phase"] == "ready"


def test_essay_during_practice_conflicts(client, con):
    post(client)
    journey.start_stage(con, "Lan")
    r = post(client)
    assert r.status_code == 409 and r.json()["detail"]


def test_essay_after_checkpoint_before_new_stage_conflicts(client, con):
    post(client)
    finish_stage(con)
    post(client)
    r = post(client)                                        # bài thứ ba khi chưa mở chặng mới
    assert r.status_code == 409


def test_serve_down_falls_back(client, app):
    def boom(*a, **k):
        raise RuntimeError("timeout")
    serve = SimpleNamespace(url="http://x", scorer=SimpleNamespace(score=boom), corrector=boom, chat=None)
    app.dependency_overrides[get_serve] = lambda: serve
    r = post(client)
    assert r.status_code == 201
    d = r.json()
    assert d["serve_error"] and d["scores"]["grammar"]["value"] == 2.5 and d["sentences"] is None


def test_sentences_group_edits(client, con):
    text = "She go to school. I like the musics and the art. Word " + " ".join(["word"] * 150) + "."
    diag = {"mastery": {}, "mastery_deberta": {}, "counts": {"K4": 1, "K13": 1, "K5": 1}, "rates": {},
            "adjusted": [], "precision": {}, "n_words": 160, "seconds": 1.0, "corrected": [],
            "edits": [{"sentence": 0, "type": "R:VERB:SVA", "orig": "go", "correction": "goes", "kc": "K4"},
                      {"sentence": 0, "type": "M:DET", "orig": "", "correction": "the", "kc": "K5"},
                      {"sentence": 1, "type": "R:NOUN:NUM", "orig": "musics", "correction": "music", "kc": "K13"}]}
    eid, _ = save_diagnosis(con, "Lan", text, FIRST, prompt="x", diag=diag)
    d = client.get(f"/api/essays/{eid}", headers=h()).json()
    assert d["sentences"][0]["text"] == "She go to school."
    e0 = d["sentences"][0]["edits"]
    assert len(e0) == 2 and e0[0]["orig"] == "go" and e0[0]["correction"] == "goes"
    assert e0[0]["label"] == "Chia động từ theo chủ ngữ" and e0[0]["criterion"] == "grammar"
    assert len(d["sentences"][1]["edits"]) == 1 and d["sentences"][2]["edits"] == []
    assert {k["code"]: k["errors"] for k in d["goal_kcs"]}["K4"] == 1
    assert d["tech"]["diag"]["counts"]["K4"] == 1


def test_essay_of_other_user_is_404(client, con):
    eid, _ = save_diagnosis(con, "Minh", ESSAY, FIRST)
    assert client.get(f"/api/essays/{eid}", headers=h("Lan")).status_code == 404


def test_essay_list(client, con):
    post(client)
    finish_stage(con)
    post(client, prompt="Career commitment")
    lst = client.get("/api/essays", headers=h()).json()
    assert [e["kind"] for e in lst] == ["diagnostic", "checkpoint"]
    assert lst[1]["scores"]["grammar"] == 2.9 and lst[0]["word_count"] == 160
