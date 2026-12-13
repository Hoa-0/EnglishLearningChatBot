"""Khối analysis trong kết quả bài viết, CEFR, giải thích từng lỗi (POST /api/essays/{id}/explain)."""
import json

import pytest

from server.deps import get_bot
from src.bkt.store import save_diagnosis
from src.chat import templates
from src.config import load_criteria
from tests.api.conftest import FIRST, h
from tests.api.test_corrections import EDITS, TEXT, essay_with


@pytest.fixture(autouse=True)
def _prec(monkeypatch):
    import server.corrections as corr
    monkeypatch.setattr(corr, "kc_precision", lambda settings=None: {"K4": 0.78, "K7": 0.56})


@pytest.fixture
def no_cefr(monkeypatch, tmp_path):
    import server.analysis as an
    monkeypatch.setattr(an, "CEFR_PATH", tmp_path / "missing.json")


@pytest.fixture
def fake_cefr(monkeypatch, tmp_path):
    import server.analysis as an
    p = tmp_path / "cefr.json"
    p.write_text(json.dumps({"version": "cefr_v1", "mean": [3.0] * 6 + [15.0, 0.7], "std": [0.5] * 6 + [4.0, 0.05],
                             "w": [0.6] * 6 + [0.1, 0.2], "cuts": [-4.0, -3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0],
                             "mattr_window": 50, "test": {"within_interval": 0.81, "n": 380}}), encoding="utf-8")
    monkeypatch.setattr(an, "CEFR_PATH", p)


class CountingBot:
    def __init__(self, fail=False):
        self.calls, self.fail, self.llm = 0, fail, None

    def explain_essay(self, ctx):
        self.calls += 1
        if self.fail:
            raise RuntimeError("máy phục vụ tắt")
        return templates.explain_essay(ctx) + "\n\nQwen nói thêm.", "llm"


@pytest.fixture
def bot(app):
    b = CountingBot()
    app.dependency_overrides[get_bot] = lambda: b
    yield b
    app.dependency_overrides.pop(get_bot, None)


def get(client, eid, user="Lan"):
    return client.get(f"/api/essays/{eid}", headers=h(user)).json()


def explain(client, eid, index, user="Lan"):
    return client.post(f"/api/essays/{eid}/explain", json={"index": index}, headers=h(user))


# --- analysis ------------------------------------------------------------------------------
def test_analysis_without_diag(client, con, no_cefr):
    eid, _ = save_diagnosis(con, "Lan", TEXT, FIRST, prompt="p")
    a = get(client, eid)["analysis"]
    assert a["errors"] is None and a["cefr"] is None and a["cefr_test"] is None
    assert a["stats"]["words"] > 150 and 0 < a["stats"]["mattr"] <= 1
    assert set(a["levels"]) == set(load_criteria()) and all(a["levels"].values())
    assert "grammar" in a["weaknesses"] and not set(a["strengths"]) & set(a["weaknesses"])


def test_analysis_with_diag_counts_errors(client, con, no_cefr):
    a = get(client, essay_with(con))["analysis"]
    assert a["errors"]["top_kcs"] == [{"kc": "K4", "n": 1, "practice_available": True}]   # K7/khác là gợi ý: không tính
    assert a["errors"]["per_100_words"] > 0


def test_practice_flag_false_when_kc_has_no_exercises(client, con, no_cefr):
    eid = essay_with(con)
    con.execute("DELETE FROM exercise WHERE kc = 'K4'")
    con.commit()
    r = get(client, eid)
    assert r["analysis"]["errors"]["top_kcs"] == [{"kc": "K4", "n": 1, "practice_available": False}]
    assert all(k["practice_available"] is (k["code"] != "K4") for k in r["goal_kcs"])


def test_edits_have_cause_and_practice_flag(client, con, no_cefr):
    con.execute("DELETE FROM exercise WHERE kc = 'K11'")
    con.commit()
    edits = get(client, essay_with(con))["corrections"]["edits"]
    assert edits[0]["cause"] and edits[0]["practice_available"] is True
    assert edits[1]["kc"] == "K11" and edits[1]["practice_available"] is False
    assert edits[2]["kc"] is None and edits[2]["cause"] is None and edits[2]["practice_available"] is False


def test_cefr_present_with_model(client, con, fake_cefr):
    r = get(client, essay_with(con))
    c = r["analysis"]["cefr"]
    assert c["label"] and c["low"] and c["high"] and "probs" not in c
    assert r["analysis"]["cefr_test"] == {"within_interval": 0.81, "n": 380}
    assert r["tech"]["cefr"]["model"] == "cefr_v1" and abs(sum(r["tech"]["cefr"]["probs"].values()) - 1) < 1e-6


def test_cefr_null_without_model(client, con, no_cefr):
    r = get(client, essay_with(con))
    assert r["analysis"]["cefr"] is None and r["tech"]["cefr"] is None


# --- explain -------------------------------------------------------------------------------
def test_explain_saves_and_second_call_does_not_call_bot(client, con, bot, no_cefr):
    eid = essay_with(con)
    r1 = explain(client, eid, 0)
    assert r1.status_code == 200 and r1.json()["source"] == "llm" and "Qwen nói thêm." in r1.json()["text"]
    r2 = explain(client, eid, 0)
    assert r2.json() == r1.json() and bot.calls == 1
    row = con.execute("SELECT kind, edit_index, essay_id, role FROM chat").fetchone()
    assert tuple(row) == ("explain", 0, eid, "assistant")


def test_explain_messages_stay_out_of_essay_chat_thread(client, con, bot, no_cefr):
    eid = essay_with(con)
    explain(client, eid, 0)
    msgs = client.get(f"/api/chat?context=essay&essay_id={eid}", headers=h()).json()["messages"]
    assert msgs == []


def test_explain_bot_failure_falls_back_to_template(client, con, app, no_cefr):
    b = CountingBot(fail=True)
    app.dependency_overrides[get_bot] = lambda: b
    try:
        r = explain(client, essay_with(con), 0)
    finally:
        app.dependency_overrides.pop(get_bot, None)
    assert r.status_code == 200 and r.json()["source"] == "template" and "“go” → “goes”" in r.json()["text"]


def test_explain_without_kc_still_works(client, con, bot, no_cefr):
    r = explain(client, essay_with(con), 2)
    assert r.status_code == 200


def test_explain_bad_index_422(client, con, bot, no_cefr):
    eid = essay_with(con)
    assert explain(client, eid, 99).status_code == 422
    assert explain(client, eid, -1).status_code == 422


def test_explain_no_diag_409(client, con, bot, no_cefr):
    eid, _ = save_diagnosis(con, "Lan", TEXT, FIRST, prompt="p")
    r = explain(client, eid, 0)
    assert r.status_code == 409 and "chẩn đoán" in r.json()["detail"]


def test_explain_other_users_essay_404(client, con, bot, no_cefr):
    assert explain(client, essay_with(con), 0, user="Minh").status_code == 404
    assert bot.calls == 0


def test_saved_template_is_retried_when_llm_available(client, con, app, no_cefr):
    class TemplateThenLLM(CountingBot):
        def explain_essay(self, ctx):
            self.calls += 1
            if self.calls == 1:
                return templates.explain_essay(ctx), "template"
            return templates.explain_essay(ctx) + "\n\nQwen.", "llm"
    b = TemplateThenLLM()
    b.llm = object()
    app.dependency_overrides[get_bot] = lambda: b
    try:
        eid = essay_with(con)
        assert explain(client, eid, 0).json()["source"] == "template"
        assert explain(client, eid, 0).json()["source"] == "llm"
        assert explain(client, eid, 0).json()["source"] == "llm" and b.calls == 2
    finally:
        app.dependency_overrides.pop(get_bot, None)


def test_saved_template_reused_without_llm(client, con, bot, no_cefr):
    b = bot
    b.explain_essay = lambda ctx: (templates.explain_essay(ctx), "template")
    eid = essay_with(con)
    explain(client, eid, 0)
    explain(client, eid, 0)
    assert con.execute("SELECT COUNT(*) FROM chat").fetchone()[0] == 1
