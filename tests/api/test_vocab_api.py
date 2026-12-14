"""API luyện từ vựng: cấp, nhóm, thẻ, lượt học, /me, tiến bộ."""
from datetime import datetime, timedelta

import pytest

from src import clock
from src.config import load_settings
from src.vocab.examples import build_examples
from tests.api.conftest import h
from tests.vocab_helpers import load_words

D0 = datetime(2026, 12, 20, 9, 0)


@pytest.fixture
def vcon(con):
    load_words(con)
    build_examples(con, load_settings())
    return con


def test_levels_default_a2(client, vcon):
    r = client.get("/api/words/levels", headers=h()).json()
    assert r["default"] == "A2"
    a2 = next(x for x in r["levels"] if x["level"] == "A2")
    assert a2 == {"level": "A2", "groups": 2, "mastered": 0, "words": 34}


def test_groups_unknown_level_400(client, vcon):
    assert client.get("/api/words/groups?level=C1", headers=h()).status_code == 400
    gs = client.get("/api/words/groups?level=A2", headers=h()).json()
    assert [g["id"] for g in gs] == ["A2-01", "A2-02"]
    assert gs[0]["size"] == 20 and gs[0]["mastery"] is None and gs[0]["new_words"] == 20 and gs[0]["cards"] == 0


def test_group_detail_marks_machine_meaning(client, vcon):
    assert client.get("/api/words/groups/A2-99", headers=h()).status_code == 404
    g = client.get("/api/words/groups/A2-02", headers=h()).json()
    moto = next(w for w in g["words"] if w["word"] == "motorbike")
    assert moto["meaning"]["vi"] == "xe máy" and moto["meaning"]["vi_label"] and moto["box"] is None


def test_cards_new_then_rate_then_due(client, vcon):
    with clock.frozen(D0):
        new = client.get("/api/words/cards/new?group=A2-01", headers=h()).json()["cards"]
        assert len(new) == 20 and new[0]["word"] == "accident" and new[0]["example"]["sentence"]
        r = client.post("/api/words/cards/rate", json={"word": "accident", "remembered": True}, headers=h())
        assert r.json()["box"] == 1
        assert client.post("/api/words/cards/rate", json={"word": "nope", "remembered": True},
                           headers=h()).status_code == 404
        assert client.get("/api/words/cards/due", headers=h()).json()["total_due"] == 0
        assert len(client.get("/api/words/cards/new?group=A2-01", headers=h()).json()["cards"]) == 19
    with clock.frozen(D0 + timedelta(days=1)):
        due = client.get("/api/words/cards/due", headers=h()).json()
        assert [c["word"] for c in due["cards"]] == ["accident"] and due["total_due"] == 1
        assert client.get("/api/me", headers=h()).json()["words_due"] == 1
        assert client.get("/api/me", headers=h("Minh")).json()["words_due"] == 0


def _answer(q):
    return 0 if q["type"] == "mcq4" else "zzz"


def test_session_flow_question_submit_next_done(client, vcon):
    assert client.get("/api/words/sessions/current", headers=h()).json()["mode"] == "none"
    st = client.post("/api/words/sessions", json={"group": "A2-01"}, headers=h()).json()
    sid = st["session_id"]
    assert st["mode"] == "question" and st["progress"] == {"step": 0, "k": 10}
    assert "answer" not in st["question"] and st["group"]["id"] == "A2-01"
    for i in range(10):
        q = client.get("/api/words/sessions/current", headers=h()).json()["question"]
        rv = client.post(f"/api/words/sessions/{sid}/submit", json={"answer": _answer(q)}, headers=h()).json()
        assert rv["mode"] == "review" and rv["review"]["key"] and "after" in rv["review"]["mastery"]
        assert rv["progress"] == {"step": i + 1, "k": 10}                 # đã nộp i + 1 câu (như QuizProgress)
        nx = client.post(f"/api/words/sessions/{sid}/next", headers=h()).json()
    assert nx["mode"] == "done" and nx["summary"]["n"] == 10
    assert client.get("/api/words/sessions/current", headers=h()).json()["mode"] == "none"


def test_session_of_other_user_404(client, vcon):
    sid = client.post("/api/words/sessions", json={"group": "A2-01"}, headers=h()).json()["session_id"]
    assert client.post(f"/api/words/sessions/{sid}/submit", json={"answer": 0}, headers=h("Minh")).status_code == 404
    assert client.post(f"/api/words/sessions/{sid}/next", headers=h("Minh")).status_code == 404
    assert client.post("/api/words/sessions", json={"group": "Z9-01"}, headers=h()).status_code == 404


def test_next_before_submit_409(client, vcon):
    sid = client.post("/api/words/sessions", json={"group": "A2-01"}, headers=h()).json()["session_id"]
    assert client.post(f"/api/words/sessions/{sid}/next", headers=h()).status_code == 409


def test_double_submit_same_review(client, vcon):
    st = client.post("/api/words/sessions", json={"group": "A2-01"}, headers=h()).json()
    sid = st["session_id"]
    a = client.post(f"/api/words/sessions/{sid}/submit", json={"answer": 0}, headers=h()).json()
    b = client.post(f"/api/words/sessions/{sid}/submit", json={"answer": 1}, headers=h()).json()
    assert a == b
    assert vcon.execute("SELECT COUNT(*) FROM vocab_attempt").fetchone()[0] == 1


def test_progress_has_vocab_block(client, vcon):
    with clock.frozen(D0):
        client.post("/api/words/cards/rate", json={"word": "car", "remembered": True}, headers=h())
    v = client.get("/api/progress", headers=h()).json()["vocab"]
    assert v["cards"] == 1 and v["boxes"] == {"1": 1}
    assert {"level": "A1", "groups": 1, "mastered": 0} in v["levels"]


def test_me_words_due_zero_for_new_user(client, vcon):
    assert client.get("/api/me", headers=h("Mới")).json()["words_due"] == 0


def test_fill_question_payload_has_no_lemma(client, vcon):
    sid = client.post("/api/words/sessions", json={"group": "A2-01"}, headers=h()).json()["session_id"]
    for _ in range(10):
        st = client.get("/api/words/sessions/current", headers=h()).json()
        if st["mode"] != "question":
            break
        q = st["question"]
        if q["kind"] == "fill":
            assert "word" not in q and "reading_title" not in q
        client.post(f"/api/words/sessions/{sid}/submit", json={"answer": 0 if q["type"] == "mcq4" else "x"}, headers=h())
        rv = client.post(f"/api/words/sessions/{sid}/next", headers=h()).json()


def test_one_session_does_not_master_group(client, vcon):
    sid = client.post("/api/words/sessions", json={"group": "A2-01"}, headers=h()).json()["session_id"]
    from src.vocab.session import VocabSession
    for _ in range(10):
        it = VocabSession.load(vcon, "Lan", load_settings()).pending_item()
        a = it["options"].index(it["answer"]) if it["type"] == "mcq4" else it["answer"][0]
        client.post(f"/api/words/sessions/{sid}/submit", json={"answer": a}, headers=h())
        nx = client.post(f"/api/words/sessions/{sid}/next", headers=h()).json()
    assert nx["summary"]["mastered"] is False
    g = client.get("/api/words/groups?level=A2", headers=h()).json()[0]
    assert g["mastery"] >= 0.75 and g["mastered"] is False and g["correct_words"] == 10 and g["need_words"] == 15
    d = client.get("/api/words/groups/A2-01", headers=h()).json()
    assert d["mastered"] is False and d["correct_words"] == 10
    assert next(x for x in client.get("/api/words/levels", headers=h()).json()["levels"] if x["level"] == "A2")["mastered"] == 0
    assert {"level": "A2", "groups": 2, "mastered": 0} in client.get("/api/progress", headers=h()).json()["vocab"]["levels"]
