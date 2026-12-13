"""Khung trợ lý (POST /api/chat) đi qua luồng chung: tham chiếu theo số trên màn hình, tiêu điểm, mở drill."""
import pytest

from src.bkt.store import save_diagnosis
from tests.api.conftest import FIRST, h
from tests.api.test_corrections import essay_with


@pytest.fixture(autouse=True)
def _prec(monkeypatch):
    import server.corrections as corr
    monkeypatch.setattr(corr, "kc_precision", lambda settings=None: {"K4": 0.78, "K7": 0.56})


def ask(client, eid, q, focus=None, user="Lan"):
    body = {"context": "essay", "essay_id": eid, "question": q}
    if focus is not None:
        body["focus_index"] = focus
    r = client.post("/api/chat", json=body, headers=h(user))
    assert r.status_code == 200, r.text
    return r.json()["messages"][1]


def test_essay_ref_end_to_end(client, con):
    eid = essay_with(con)
    edits = client.get(f"/api/essays/{eid}", headers=h()).json()["corrections"]["edits"]
    m = ask(client, eid, "lỗi thứ hai sai gì")
    assert m["meta"]["refs"] == {"n": 2} and m["meta"]["intent"] == "about_error"
    assert edits[1]["correction"] in m["text"] or (edits[1]["orig"] and edits[1]["orig"] in m["text"])
    thread = client.get(f"/api/chat?context=essay&essay_id={eid}", headers=h()).json()["messages"]
    assert thread[-1]["meta"]["refs"] == {"n": 2}


def test_focus_index_from_card(client, con):
    eid = essay_with(con)
    m = ask(client, eid, "câu đó sai ở đâu", focus=3)
    assert m["meta"]["refs"] == {"n": 3}
    m = ask(client, eid, "còn lỗi tiếp theo thì sao")
    assert "3 lỗi" in m["text"] and m["source"] == "template"
    m = ask(client, eid, "lỗi đó nghĩa là gì")                      # tiêu điểm vẫn là lỗi 3 (lưu chat_memory)
    assert m["meta"]["refs"] == {"n": 3}


def test_essay_without_diagnosis_ref(client, con):
    eid, _ = save_diagnosis(con, "Lan", "word " * 160, FIRST, prompt="p")
    m = ask(client, eid, "lỗi thứ hai sai gì")
    assert "chưa có lỗi" in m["text"] and m["source"] == "template"


def test_similar_exercise_opens_drill(client, con):
    eid = essay_with(con)
    m = ask(client, eid, "cho mình bài tương tự lỗi số 1")
    assert m["meta"]["drill"]["drill_id"] and m["meta"]["drill"]["kc"] == "K4"
    cur = client.get("/api/drills/current", headers=h()).json()
    assert cur["mode"] == "question" and cur["kc"] == "K4" and cur["drill_id"] == m["meta"]["drill"]["drill_id"]


def test_old_intent_path_unchanged(client, con):
    eid = essay_with(con)
    sugg = client.get(f"/api/chat?context=essay&essay_id={eid}", headers=h()).json()["suggestions"]
    r = client.post("/api/chat", json={"context": "essay", "essay_id": eid, "question": sugg[0]["label"],
                                       "intent": sugg[0]["intent"]}, headers=h())
    assert r.status_code == 200 and r.json()["messages"][1]["meta"] is None


def test_question_too_long_422(client, con):
    eid = essay_with(con)
    r = client.post("/api/chat", json={"context": "essay", "essay_id": eid, "question": "x" * 501}, headers=h())
    assert r.status_code == 422


def test_card_question_targets_card_even_without_reference_words(client, con):
    eid = essay_with(con)
    edits = client.get(f"/api/essays/{eid}", headers=h()).json()["corrections"]["edits"]
    e = edits[0]
    m = ask(client, eid, f"Vì sao “{e['orig']}” nên sửa thành “{e['correction']}”?", focus=1)
    assert m["meta"]["refs"] == {"n": 1} and m["meta"]["intent"] == "about_error"


def test_open_chat_drill_answer_never_leaks(client, con, app):
    import json as _json

    from server.deps import get_bot
    from src.chat.bot import ChatBot
    eid = essay_with(con)
    m = ask(client, eid, "cho mình bài tương tự lỗi số 1")
    pend = con.execute("SELECT e.answer FROM drill d JOIN exercise e ON e.id = d.pending_exercise_id "
                       "WHERE d.id = ?", (m["meta"]["drill"]["drill_id"],)).fetchone()
    answer = _json.loads(pend[0])

    class LLM:
        def __call__(self, messages, max_new_tokens=320):
            return "knowledge" if "ĐÚNG MỘT nhãn" in messages[-1]["content"] else f"Đáp án là: {answer}"
    app.dependency_overrides[get_bot] = lambda: ChatBot(llm=LLM())
    try:
        reply = ask(client, eid, "khi nào dùng mạo từ")
    finally:
        app.dependency_overrides.pop(get_bot, None)
    assert answer not in reply["text"]
