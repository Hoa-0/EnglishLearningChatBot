"""API trò chuyện nhiều phiên (/api/tutor): sở hữu phiên, tiêu đề, kiểm câu hỏi, ngữ cảnh không lộ đáp án."""
import json

from server.deps import get_bot
from src.chat.bot import ChatBot
from tests.api.conftest import ESSAY, h


def new(client, user="Lan"):
    r = client.post("/api/tutor/sessions", headers=h(user))
    assert r.status_code == 201
    return r.json()["session"]["id"]


def send(client, sid, q, user="Lan"):
    return client.post(f"/api/tutor/sessions/{sid}/messages", json={"question": q}, headers=h(user))


def test_create_list_sessions(client):
    b = new(client)
    send(client, b, "chào")
    a = new(client)
    send(client, a, "chào")
    ids = [s["id"] for s in client.get("/api/tutor/sessions", headers=h()).json()["sessions"]]
    assert ids[0] == a and set(ids) == {a, b}
    assert client.get("/api/tutor/sessions", headers=h("Minh")).json()["sessions"] == []


def test_session_owner_404(client):
    sid = new(client)
    for r in (client.get(f"/api/tutor/sessions/{sid}", headers=h("Minh")), send(client, sid, "hi", user="Minh"),
              client.get("/api/tutor/sessions/khong-co", headers=h()), send(client, "khong-co", "hi")):
        assert r.status_code == 404 and r.json()["detail"] == "Không tìm thấy cuộc trò chuyện này."


def test_message_sets_title_and_truncates(client):
    sid = new(client)
    r = send(client, sid, "b" * 120)
    assert r.status_code == 200 and len(r.json()["messages"]) == 2
    s = client.get(f"/api/tutor/sessions/{sid}", headers=h()).json()
    assert s["session"]["title"] == "b" * 72 and [m["role"] for m in s["messages"]] == ["user", "assistant"]
    assert "suggestions" in s and "mode" in s


def test_question_validation_422(client):
    sid = new(client)
    assert send(client, sid, "   ").status_code == 422
    assert send(client, sid, "x" * 501).status_code == 422


def test_tutor_no_essay_answers(client):
    sid = new(client)
    r = send(client, sid, "lỗi thứ hai sai gì")
    assert r.status_code == 200 and "chưa có lỗi" in r.json()["messages"][1]["text"]


class Recorder:
    def __init__(self):
        self.calls = []

    def __call__(self, messages, max_new_tokens=320):
        self.calls.append(messages)
        return "knowledge" if "ĐÚNG MỘT nhãn" in messages[-1]["content"] else "Trả lời."


def test_tutor_context_has_no_pending_answer(client, app, con):
    client.post("/api/essays", json={"text": ESSAY, "prompt": "p"}, headers=h("Nguyễn Văn Bảo"))
    client.post("/api/journey/stages", headers=h("Nguyễn Văn Bảo"))
    row = con.execute("SELECT e.answer FROM path p JOIN exercise e ON e.id = p.pending_exercise_id "
                      "WHERE p.user_id = ?", ("Nguyễn Văn Bảo",)).fetchone()
    assert row is not None
    answer = json.loads(row[0])
    rec = Recorder()
    app.dependency_overrides[get_bot] = lambda: ChatBot(llm=rec)
    try:
        sid = new(client, "Nguyễn Văn Bảo")
        r = send(client, sid, "khi nào dùng mạo từ", user="Nguyễn Văn Bảo")
        assert r.status_code == 200
    finally:
        app.dependency_overrides.pop(get_bot, None)
    sent = json.dumps(rec.calls, ensure_ascii=False)
    assert rec.calls and answer not in sent and "Nguyễn Văn Bảo" not in sent and "Bảo" not in sent


def test_new_session_reuses_latest_empty_one(client):
    a = new(client)
    assert new(client) == a and new(client) == a          # bấm "mới" nhiều lần / StrictMode chạy hai lần
    assert new(client, user="Minh") != a                  # phiên trống của người khác không dùng lại
    send(client, a, "chào")
    b = new(client)
    assert b != a and new(client) == b
    assert len(client.get("/api/tutor/sessions", headers=h()).json()["sessions"]) == 2


def test_get_session_builds_learner_context_once(client, monkeypatch):
    import server.routers.tutor as tutor
    from src.chat.context import learner_context
    calls = []
    monkeypatch.setattr(tutor, "_latest_diagnosed", lambda con, user: {"id": 1})   # có bài đã chẩn đoán
    monkeypatch.setattr(tutor, "load_diag", lambda con, eid: None)
    monkeypatch.setattr(tutor, "corrections_view", lambda con, row, diag, settings: {"edits": []})

    def counting(*a, **k):
        calls.append(1)
        return learner_context(*a, **k)
    monkeypatch.setattr(tutor, "learner_context", counting)
    sid = new(client)
    assert client.get(f"/api/tutor/sessions/{sid}", headers=h()).status_code == 200
    assert len(calls) == 1
