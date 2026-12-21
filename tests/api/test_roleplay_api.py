"""API thực hành hội thoại đóng vai (/api/roleplay): cần máy phục vụ, lượt + lỗi, câu hỏi phụ, kết thúc, quyền."""
import re
from types import SimpleNamespace

import pytest

from server.deps import get_bot, get_serve
from server.routers import roleplay as router_mod
from src.chat.bot import ChatBot

from tests.api.conftest import h


def _llm(messages, max_new_tokens=100):
    if messages[0]["role"] == "system" and "completed tasks" in messages[0]["content"]:     # chấm mục tiêu
        return '[{"task": 1, "done": true, "line": 1}, {"task": 2, "done": false, "line": null}, ' \
               '{"task": 3, "done": false, "line": null}]'
    if messages[0]["role"] == "system" and "role-playing" in messages[0]["content"]:
        return "Waiter: Sure! Would you like it hot or iced?\nLearner: Iced."
    return "“Hóa đơn” là receipt."


def _finder(serve):
    def find(text):
        m = re.search(r"(?<!\w)cake(?!\w)", text)
        if not m:
            return []
        return [{"orig": "cake", "correction": "cakes", "kc": "K13", "type": "R:NOUN:NUM", "char_start": m.start(),
                 "char_end": m.end(), "sentence": 0}]
    return find


@pytest.fixture
def served(app, monkeypatch):
    app.dependency_overrides[get_serve] = lambda: SimpleNamespace(chat=_llm, corrector=lambda s: s)
    app.dependency_overrides[get_bot] = lambda: ChatBot(_llm, {"chat": {}})
    monkeypatch.setattr(router_mod, "error_finder", _finder)
    yield app
    app.dependency_overrides.pop(get_serve, None)
    app.dependency_overrides.pop(get_bot, None)


def test_situations_without_serve_marks_unavailable(client):
    r = client.get("/api/roleplay/situations", headers=h())
    assert r.status_code == 200
    d = r.json()
    assert d["available"] is False and d["message"] and len(d["situations"]) == 10
    assert client.post("/api/roleplay/sessions", json={"situation": "cafe_order"}, headers=h()).status_code == 503


def test_full_session(client, served, con):
    before = con.execute("SELECT COUNT(*) FROM mastery").fetchone()[0]
    r = client.post("/api/roleplay/sessions", json={"situation": "cafe_order"}, headers=h())
    assert r.status_code == 201
    s = r.json()["session"]
    assert s["situation"]["cefr"] == "A2" and [t["role"] for t in s["turns"]] == ["bot"]

    r = client.post(f"/api/roleplay/sessions/{s['id']}/turns", json={"text": "Two cake, please."}, headers=h())
    assert r.status_code == 200
    user_turn, bot_turn = r.json()["turns"]
    assert user_turn["errors"][0]["kc"] == "K13" and user_turn["errors"][0]["sentence_fixed"] == "Two cakes, please."
    assert bot_turn["text"] == "Sure! Would you like it hot or iced?"          # bỏ tên vai và lượt viết thay

    r = client.post(f"/api/roleplay/sessions/{s['id']}/turns", json={"text": "Từ 'hóa đơn' tiếng Anh là gì?"},
                    headers=h())
    q, side = r.json()["turns"]
    assert q["side"] and side["role"] == "side" and "receipt" in side["text"] and "Quay lại hội thoại" in side["text"]

    r = client.post(f"/api/roleplay/sessions/{s['id']}/end", headers=h())
    summary = r.json()["summary"]
    assert summary["turns"] == 1 and [e["kc"] for e in summary["errors"]] == ["K13"]
    assert [(g["id"], g["achieved"], g["evidence"]) for g in summary["goals"]] == [
        ("order", True, "Two cake, please."), ("price", False, None), ("pay", False, None)]
    assert summary["talk_mastery"]["level"] == "A2"
    assert client.post(f"/api/roleplay/sessions/{s['id']}/turns", json={"text": "Bye."}, headers=h()).status_code == 409
    rows = con.execute("SELECT source FROM error_log WHERE user_id = 'Lan'").fetchall()
    assert [r["source"] for r in rows] == ["conversation"]
    assert con.execute("SELECT COUNT(*) FROM mastery").fetchone()[0] == before
    d = client.get("/api/roleplay/situations", headers=h()).json()
    assert d["sessions"][0]["id"] == s["id"] and d["sessions"][0]["status"] == "done"
    assert [m["practiced"] for m in d["mastery"]] == [True, False, False]


def test_other_user_gets_404(client, served):
    sid = client.post("/api/roleplay/sessions", json={"situation": "cafe_order"}, headers=h()).json()["session"]["id"]
    assert client.get(f"/api/roleplay/sessions/{sid}", headers=h("Minh")).status_code == 404
    assert client.post(f"/api/roleplay/sessions/{sid}/turns", json={"text": "Hi"}, headers=h("Minh")).status_code == 404


def test_unknown_situation_and_bad_turn(client, served):
    assert client.post("/api/roleplay/sessions", json={"situation": "moon"}, headers=h()).status_code == 404
    sid = client.post("/api/roleplay/sessions", json={"situation": "cafe_order"}, headers=h()).json()["session"]["id"]
    assert client.post(f"/api/roleplay/sessions/{sid}/turns", json={"text": "  "}, headers=h()).status_code == 422


def test_situations_show_goals_phrases_and_talk_mastery(client):
    d = client.get("/api/roleplay/situations", headers=h()).json()
    cafe = next(s for s in d["situations"] if s["id"] == "cafe_order")
    assert [g["id"] for g in cafe["goals"]] == ["order", "price", "pay"]
    assert cafe["goals"][0]["vi"] and len(cafe["goals"][0]["phrases"]) >= 2 and "en" not in cafe["goals"][0]
    assert [m["level"] for m in d["mastery"]] == ["A2", "B1", "B2"]
    assert d["mastery"][0]["p"] == pytest.approx(0.3) and d["mastery"][0]["label"]
    assert [m["practiced"] for m in d["mastery"]] == [False, False, False]      # chưa luyện: không hiện 30%


def test_end_needs_serve_while_active(client, served, app):
    sid = client.post("/api/roleplay/sessions", json={"situation": "cafe_order"}, headers=h()).json()["session"]["id"]
    client.post(f"/api/roleplay/sessions/{sid}/turns", json={"text": "A tea, please."}, headers=h())
    app.dependency_overrides[get_serve] = lambda: None
    assert client.post(f"/api/roleplay/sessions/{sid}/end", headers=h()).status_code == 503
    assert client.get(f"/api/roleplay/sessions/{sid}", headers=h()).json()["session"]["status"] == "active"


def test_end_judge_failure_keeps_session_open(client, served, app):
    def broken(messages, max_new_tokens=100):
        if "completed tasks" in messages[0]["content"]:
            return "I think the learner did well."
        return _llm(messages, max_new_tokens)
    app.dependency_overrides[get_serve] = lambda: SimpleNamespace(chat=broken, corrector=lambda s: s)
    sid = client.post("/api/roleplay/sessions", json={"situation": "cafe_order"}, headers=h()).json()["session"]["id"]
    client.post(f"/api/roleplay/sessions/{sid}/turns", json={"text": "A tea, please."}, headers=h())
    r = client.post(f"/api/roleplay/sessions/{sid}/end", headers=h())
    assert r.status_code == 503 and "kết thúc lại" in r.json()["detail"]
    assert client.get(f"/api/roleplay/sessions/{sid}", headers=h()).json()["session"]["status"] == "active"


def test_progress_has_talk(client, served):
    sid = client.post("/api/roleplay/sessions", json={"situation": "cafe_order"}, headers=h()).json()["session"]["id"]
    client.post(f"/api/roleplay/sessions/{sid}/turns", json={"text": "Two cake, please."}, headers=h())
    client.post(f"/api/roleplay/sessions/{sid}/end", headers=h())
    t = client.get("/api/progress", headers=h()).json()["talk"]
    assert t["sessions"] == 1 and t["goals_done"] == 1 and t["goals_total"] == 3
    a2 = next(m for m in t["levels"] if m["level"] == "A2")
    assert a2["p"] != pytest.approx(0.3) and a2["label"]


def test_end_without_english_turns_needs_no_serve(client, served, app):
    sid = client.post("/api/roleplay/sessions", json={"situation": "cafe_order"}, headers=h()).json()["session"]["id"]
    app.dependency_overrides[get_serve] = lambda: None
    r = client.post(f"/api/roleplay/sessions/{sid}/end", headers=h())
    assert r.status_code == 200 and r.json()["summary"]["goals"] is None
    assert client.post(f"/api/roleplay/sessions/{sid}/end", headers=h()).status_code == 200   # đã xong: trả tóm tắt cũ
