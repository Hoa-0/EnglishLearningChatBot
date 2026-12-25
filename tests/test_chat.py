"""MR6 · Chatbot giải thích lỗi: ngữ cảnh, câu mẫu, chặn lộ đáp án, gợi ý giảm trọng số BKT, chỉ đọc trạng thái."""
import json
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.bkt.model import bkt_update
from src.bkt.store import get_mastery, load_exercise, save_diagnosis, submit_attempt
from src.chat import store as chat_store
from src.chat import templates
from src.chat.bot import LLM_LABEL, ChatBot, leaks
from src.chat.context import (essay_context, example_for_kc, exercise_context, format_answer, planner_reason,
                              word_changes)
from src.config import load_criteria, load_edges, load_kcs, load_settings
from src.db import connect, create_schema, load_graph
from src.planner.session import PathSession

CRIT = load_criteria()
KCS = [k["code"] for k in load_kcs()]
CFG = load_settings()


@pytest.fixture
def con(tmp_path):
    c = connect(tmp_path / "t.db")
    create_schema(c)
    load_graph(c, load_kcs(), load_edges())
    c.executemany("INSERT INTO exercise(kc,type,prompt,options,answer,difficulty,source) VALUES (?,?,?,?,?,?,?)", [
        ("K4", "fix", "He go to school every day.", None, json.dumps("He goes to school every day."), 0.3,
         json.dumps({"corpus": "wi", "errant": "R:VERB:SVA"})),
        ("K4", "choose", "Chọn câu viết đúng.", json.dumps(["They goes home.", "They go home."]),
         json.dumps("They go home."), 0.3, json.dumps({"corpus": "wi", "errant": "R:VERB:SVA"})),
        ("K5", "fill", "I saw ___ elephant.", None, json.dumps(["an"]), 0.2, json.dumps({"book": "bissonnette"})),
        ("K11", "mcq4", "It rained. ___, we stayed home.", json.dumps(["Therefore", "Although", "Despite", "Unless"]),
         json.dumps("Therefore"), 0.5, json.dumps({"book": "british_council"})),
        ("K4", "fix", "She like apples.", None, json.dumps("She likes apples."), 0.5, json.dumps({"corpus": "fce"})),
    ])
    c.executemany("INSERT INTO exercise(kc,type,prompt,options,answer,difficulty,source) VALUES (?,?,?,?,?,?,?)",
                  [(k, "fix", f"wrong {k} {i}", None, json.dumps(f"Right {k} {i}."), (0.2, 0.5, 0.8)[i % 3],
                    json.dumps({"corpus": "test"})) for k in KCS for i in range(20)])
    c.commit()
    return c


def ex(con, i):
    return load_exercise(con, i)


class FakeLLM:
    def __init__(self, reply="ok", fail=False):
        self.reply, self.fail, self.calls = reply, fail, []

    def __call__(self, messages, max_new_tokens=320):
        self.calls.append(messages)
        if self.fail:
            raise RuntimeError("máy phục vụ tắt")
        return self.reply


# --- ngữ cảnh -----------------------------------------------------------------------
def test_word_changes_and_answer_formatting(con):
    assert word_changes("He go to school.", "He goes to school.") == [("go", "goes")]
    assert word_changes("I saw elephant.", "I saw an elephant.") == [("", "an")]
    choose = ex(con, 2)
    assert format_answer(choose, 1) == "They go home."                   # choose lưu chỉ số phương án
    ctx = exercise_context(choose, answer=0, correct=False)
    assert ctx["wrong_sentence"] == "They goes home." and ctx["changes"] == [("goes", "go")]


def test_hidden_context_has_no_answer(con):
    for i in (1, 2, 3, 4):
        ctx = exercise_context(ex(con, i), reveal=False)
        assert "key_text" not in ctx and "changes" not in ctx and "answer_text" not in ctx
        assert ctx["key_values"]                                          # chỉ dùng để kiểm tra lộ đáp án


def test_planner_reason_mentions_goal_prereq_and_difficulty():
    r = planner_reason("K4", "P", 0.3, 0.42, ["grammar"], ["K4"], "knowlp_g")
    assert "K4" in r and "Ngữ pháp" in r and "lợi ích kỳ vọng" in r and "0.30" in r and "0.42" in r
    r = planner_reason("K9", "P", 0.5, 0.4, ["syntax", "cohesion"], ["K11"], "knowlp")    # K9 -> K10 -> K11
    assert "thuộc tiêu chí mục tiêu" in r
    r = planner_reason("K2", "P", 0.5, 0.4, ["cohesion"], ["K11", "K12"], "knowlp")     # K2 -> K9 -> ... -> K11
    assert "tiên quyết" in r and "K11" in r
    r = planner_reason("K13", "S", 0.5, 0.4, ["grammar"], ["K4"], "knowlp", detour_from="K4")
    assert "S-Agent" in r and "K4" in r


def test_example_is_another_exercise_of_same_kc(con):
    wrong, right = example_for_kc(con, "K4", exclude_id=1, seed=0)
    assert wrong != "He go to school every day." and right


# --- câu mẫu ----------------------------------------------------------------------
def test_template_explanation_has_key_change_and_rule(con):
    ctx = exercise_context(ex(con, 1), answer="He go to school every day.", correct=False)
    text = templates.explain(ctx)
    assert "He goes to school every day." in text and "“go” → “goes”" in text
    assert "Hòa hợp chủ–vị" in text and load_kcs()[3]["rule"] in text


@pytest.mark.parametrize("i", [1, 2, 3, 4, 5])
def test_template_hints_never_contain_the_answer(con, i):
    ctx = exercise_context(ex(con, i), reveal=False)
    text, src = ChatBot(llm=None).hint(ctx)
    assert src == "template" and not leaks(text, ctx["key_values"])


def test_every_kc_hint_template_is_generic():
    for k in load_kcs():
        assert k["rule"] and k["hint"]
        assert not leaks(k["hint"], ["a", "an", "the", "in", "on", "at", "however", "because", "goes"]), k["code"]


def test_template_answers_for_all_suggestions(con):
    ctx = exercise_context(ex(con, 1), answer="x", correct=False, reason="vì lý do",
                           example=example_for_kc(con, "K4", 1))
    for label, intent in templates.exercise_suggestions(ctx):
        assert templates.answer_exercise(intent, ctx)
    scores = dict(zip(CRIT, [3.5, 3.5, 3.5, 3.5, 2.5, 3.5]))
    m = {k: 0.6 for k in KCS} | {"K4": 0.3}
    diag = {"counts": {"K4": 3, "K1": 1}, "edits": [{"kc": "K4", "orig": "go", "correction": "goes"}]}
    ectx = essay_context({"text": "t", "prompt": "p"}, scores, m, ["grammar"], ["K3", "K4"], diag=diag,
                         second={"text": "t2"}, second_scores=dict(scores, grammar=2.9, cohesion=3.2))
    for label, intent in templates.diagnose_suggestions(ectx) + templates.rewrite_suggestions(ectx):
        assert templates.answer_essay(intent, ectx)
    assert "K4" in templates.answer_essay("diag_errors", ectx) and "“go” → “goes”" in templates.answer_essay(
        "diag_errors", ectx)
    assert "Ngữ pháp +0.40" in templates.answer_essay("rw_progress", ectx)
    assert "Liên kết -0.30" in templates.answer_essay("rw_drop", ectx)


# --- Qwen: dùng khi có, chặn lộ đáp án, quay về mẫu khi lỗi -------------------------------
def test_leak_detection():
    assert leaks("Câu đúng là: He goes to school every day!", ["He goes to school every day."])
    assert leaks("Hãy điền “an” vào chỗ trống.", ["an"])
    assert not leaks("Xét danh từ bắt đầu bằng nguyên âm.", ["an"])
    assert not leaks("planning", ["an"])                                  # so nguyên từ, không so chuỗi con


def test_llm_hint_that_leaks_is_replaced(con):
    ctx = exercise_context(ex(con, 3), reveal=False)
    bot = ChatBot(llm=FakeLLM("Đáp án là an."))
    text, src = bot.hint(ctx)
    assert src == "template" and not leaks(text, ["an"]) and bot.last_error
    ok = ChatBot(llm=FakeLLM("Chú ý âm đầu của danh từ."))
    assert ok.hint(ctx) == ("Chú ý âm đầu của danh từ.", "llm")
    sent = " ".join(m["content"] for m in ok.llm.calls[0])
    assert "Đáp án đúng" not in sent and "Người học trả lời" not in sent  # không gửi đáp án khi xin gợi ý
    with pytest.raises(ValueError):
        ok.hint(exercise_context(ex(con, 3)))                              # ngữ cảnh có đáp án bị từ chối


def test_llm_used_for_explain_and_falls_back_on_error(con):
    ctx = exercise_context(ex(con, 1), answer="He go to school every day.", correct=False)
    llm = FakeLLM("Chủ ngữ He là số ít nên động từ thêm -s.")
    text, src = ChatBot(llm=llm).explain(ctx)
    base = templates.explain(ctx)                                   # câu mẫu luôn đứng trước, Qwen bên dưới
    assert src == "llm" and text.startswith(base) and text.endswith("Chủ ngữ He là số ít nên động từ thêm -s.")
    assert text.index(LLM_LABEL) > len(base) - 1
    sent = "\n".join(m["content"] for m in llm.calls[0])
    assert "He goes to school every day." in sent and "Người học trả lời" in sent
    bot = ChatBot(llm=FakeLLM(fail=True))
    text, src = bot.explain(ctx)
    assert src == "template" and "He goes to school every day." in text and "máy phục vụ tắt" in bot.last_error
    assert bot.ask("Vì sao?", ctx) == (templates.NO_LLM_FREE, "template")


def test_free_question_sends_recent_history_only(con):
    ctx = exercise_context(ex(con, 1), answer="x", correct=False)
    llm = FakeLLM("trả lời")
    hist = [{"role": "user" if i % 2 == 0 else "assistant", "text": f"m{i}"} for i in range(30)]
    ChatBot(llm=llm, cfg=dict(CFG, chat=dict(CFG["chat"], history_turns=2))).ask("Hỏi", ctx, hist)
    contents = [m["content"] for m in llm.calls[0]]
    assert "m29" in contents and "m26" in contents and "m25" not in contents and contents[-1] == "Hỏi"


# --- BKT có gợi ý, chỉ đọc --------------------------------------------------------------
def test_hinted_attempt_uses_weighted_update(con):
    save_diagnosis(con, "u", "e " * 160, {c: 3.0 for c in CRIT})
    before = get_mastery(con, "u")["K4"]
    r = submit_attempt(con, "u", 1, "He goes to school every day.", hinted=True, hint_weight=0.5)
    full = bkt_update(before, True, "fix", CFG["bkt"])
    assert r["after"] == pytest.approx(before + 0.5 * (full - before))
    assert con.execute("SELECT hinted FROM attempt").fetchone()[0] == 1
    r2 = submit_attempt(con, "u", 5, "She like apples.", hinted=False)          # sai, không gợi ý: BKT thường
    assert r2["after"] == pytest.approx(bkt_update(r2["before"], False, "fix", CFG["bkt"]))
    with pytest.raises(ValueError):
        submit_attempt(con, "u", 1, "x", hinted=True, hint_weight=1.5)


def test_chat_messages_do_not_touch_mastery_or_path(con):
    save_diagnosis(con, "u", "e " * 160, dict(zip(CRIT, [3.5, 3.5, 3.5, 3.5, 2.5, 3.5])))
    s = PathSession.start(con, "u", seed=0)
    snap = lambda: (get_mastery(con, "u"), con.execute("SELECT * FROM path").fetchall()[0][:],  # noqa: E731
                    con.execute("SELECT COUNT(*) FROM attempt").fetchone()[0])
    before = snap()
    cur = s.current()
    ctx = exercise_context(cur["exercise"], reveal=False)
    bot = ChatBot(llm=FakeLLM("gợi ý"))
    bot.hint(ctx)
    bot.ask("Hỏi tự do", exercise_context(cur["exercise"], answer="x", correct=False))
    chat_store.add_message(con, "u", "path", "user", "free", "Hỏi tự do", path_id=s.path_id, step=1)
    chat_store.add_message(con, "u", "path", "assistant", "free", "Trả lời", source="llm", path_id=s.path_id, step=1)
    assert snap() == before
    assert [m["text"] for m in chat_store.thread(con, "u", "path", path_id=s.path_id, step=1)] == ["Hỏi tự do",
                                                                                                    "Trả lời"]


# --- phiên lộ trình: xem kết quả, gợi ý ---------------------------------------------------
def test_session_review_and_hint_flags_persist(con):
    save_diagnosis(con, "u", "e " * 160, dict(zip(CRIT, [3.5, 3.5, 3.5, 3.5, 2.5, 3.5])))
    s = PathSession.start(con, "u", seed=0)
    assert not s.reviewing and not s.hinted
    s.hint()
    assert PathSession.load(con, "u").hinted                               # tải lại trang vẫn nhớ đã gợi ý
    fb = s.submit(s.current()["exercise"]["answer"])
    assert fb["hinted"] and fb["answer"] == fb["exercise"]["answer"] and fb["correct"]
    again = PathSession.load(con, "u")
    assert again.reviewing and not again.hinted                            # đang xem kết quả bài 1
    with pytest.raises(RuntimeError):
        again.hint()                                                        # không xin gợi ý khi đang xem kết quả
    again.next()
    assert not PathSession.load(con, "u").reviewing
    assert PathSession.load(con, "u").current()["step"] == 2


def test_old_db_gets_hinted_column(tmp_path):
    p = tmp_path / "old.db"
    raw = sqlite3.connect(p)
    raw.execute("CREATE TABLE attempt (id INTEGER PRIMARY KEY, user_id TEXT NOT NULL, exercise_id INTEGER NOT NULL, "
                "path_id TEXT, step INTEGER, agent TEXT, answer TEXT, correct INTEGER NOT NULL, mastery_before REAL, "
                "mastery_after REAL, created_at TEXT)")
    raw.execute("INSERT INTO attempt(user_id, exercise_id, correct) VALUES ('u', 1, 1)")
    raw.commit()
    raw.close()
    c = connect(p)
    create_schema(c)
    create_schema(c)                                                        # chạy lại không lỗi
    assert c.execute("SELECT hinted FROM attempt").fetchone()[0] == 0


# --- Giải thích từng lỗi trên bài viết ----------------------------------------------------
def _essay_edit_ctx(kc="K4"):
    from src.chat.context import essay_edit_context
    return essay_edit_context(sentence="She go to school by bus.", orig="go", correction="goes",
                              corrected_sentence="She goes to school by bus.", kc=kc)


def test_essay_edit_template_has_change_rule_and_cause():
    ctx = _essay_edit_ctx()
    k4 = {k["code"]: k for k in load_kcs()}["K4"]
    text = templates.explain_essay(ctx)
    assert "“go” → “goes”" in text and k4["rule"] in text and k4["cause_vi"] in text


def test_essay_edit_template_without_kc():
    text = templates.explain_essay(_essay_edit_ctx(kc=None))
    assert "“go” → “goes”" in text and "Quy tắc" not in text


def test_explain_essay_llm_after_label_and_gets_example():
    seen = []

    def llm(msgs, **kw):
        seen.append(msgs)
        return "Vì chủ ngữ She là số ít nên “go” phải thành “goes”."
    text, src = ChatBot(llm=llm, cfg=CFG).explain_essay(_essay_edit_ctx())
    assert src == "llm" and text.index(LLM_LABEL) < text.index("Vì chủ ngữ")
    assert text.startswith(templates.explain_essay(_essay_edit_ctx()))
    joined = "\n".join(m["content"] for m in seen[0])
    k4 = {k["code"]: k for k in load_kcs()}["K4"]
    assert k4["explain_example"]["explanation"] in joined and "She goes to school by bus." in joined


def test_explain_essay_model_part_only_for_listed_kcs():
    calls = []

    def llm(msgs, **kw):
        calls.append(msgs)
        return "Trước “new laptop” cần “a”."
    ctx = _essay_edit_ctx(kc="K5")                                        # K5 không trong chat.llm_explain_kcs
    text, src = ChatBot(llm=llm, cfg=CFG).explain_essay(ctx)
    assert calls == [] and src == "template" and text == templates.explain_essay(ctx)


def test_explain_essay_model_part_must_pass_vet():
    bot = ChatBot(llm=lambda msgs, **kw: "Thật ra câu gốc vẫn đúng, “go” cũng được.", cfg=CFG)
    text, src = bot.explain_essay(_essay_edit_ctx())
    assert src == "template" and text == templates.explain_essay(_essay_edit_ctx())


def test_explain_essay_falls_back_to_template_on_error():
    def boom(msgs, **kw):
        raise RuntimeError("down")
    bot = ChatBot(llm=boom, cfg=CFG)
    text, src = bot.explain_essay(_essay_edit_ctx())
    assert src == "template" and text == templates.explain_essay(_essay_edit_ctx()) and bot.last_error


def test_leaks_ignores_short_answers():
    from src.chat.bot import leaks
    assert not leaks("Use a here", ["a"])
    assert not leaks("I want to go", ["to"])


def test_leaks_curly_quote_and_boundary():
    from src.chat.bot import leaks
    assert leaks("Write don’t here", ["don't"])
    assert not leaks("cats are cute", ["cat"])
    assert leaks("the big red car is here", ["big red car"])


# --- câu mẫu không lặp lại khối giải thích đã hiện; quy tắc theo điểm ngữ pháp khi có -------------------------
def test_why_template_differs_from_opening_explanation(con):
    ctx = exercise_context(ex(con, 1), answer="He go to school every day.", correct=False,
                           example=example_for_kc(con, "K4", 1))
    why = templates.answer_exercise("why", ctx)
    assert why != templates.explain(ctx) and "Quy tắc —" not in why
    assert "“go” → “goes”" in why and load_kcs()[3]["hint"] in why


def test_reviewed_point_rule_replaces_kc_rule(con):
    point = {"id": "sva_verb_s", "name_vi": "Động từ thêm -s", "rule_vi": "Chủ ngữ số ít thì động từ thêm -s.",
             "reviewed": True}
    ctx = exercise_context(ex(con, 1), answer="x", correct=False, point=point)
    text = templates.explain(ctx)
    assert "Quy tắc — Động từ thêm -s: Chủ ngữ số ít thì động từ thêm -s." in text
    assert load_kcs()[3]["rule"] not in text


def test_unreviewed_point_keeps_kc_rule(con):
    point = {"id": "x", "name_vi": "Chưa kiểm", "rule_vi": "Quy tắc chưa kiểm.", "reviewed": False}
    ctx = exercise_context(ex(con, 1), answer="x", correct=False, point=point)
    assert load_kcs()[3]["rule"] in templates.explain(ctx)


def test_chatbot_accepts_full_settings_or_the_chat_block():
    assert ChatBot(llm=None, cfg=CFG).cfg["llm_explain_kcs"] == CFG["chat"]["llm_explain_kcs"]
    assert ChatBot(llm=None, cfg=CFG["chat"]).cfg["llm_explain_kcs"] == CFG["chat"]["llm_explain_kcs"]
