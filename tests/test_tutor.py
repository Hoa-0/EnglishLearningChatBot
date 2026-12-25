"""Luồng trả lời chung của trợ lý (src/chat/tutor.py): tham chiếu, ý định, căn cứ, hậu kiểm, trí nhớ."""
import json

import pytest

from src.bkt.store import save_diagnosis
from src.chat import store
from src.chat.bot import LLM_LABEL, ChatBot
from src.chat.intent import load_rules
from src.chat.refs import edit_objects
from src.chat.tutor import maybe_summarize, respond
from src.config import load_criteria, load_edges, load_kcs, load_settings
from src.db import connect, create_schema, load_graph
from src.kb.grammar import load_cards_from_config
from src.kb.search import build_index
from src.kb.store import write_kb

KCS = {k["code"]: k for k in load_kcs()}
SETTINGS = load_settings()
RULES = load_rules()
TEXT = "She go to school. I bought new laptop. He like it."
EDITS = [{"orig": "go", "correction": "goes", "kc": "K4", "char_start": 4, "char_end": 6, "type": "R:VERB:SVA"},
         {"orig": "new", "correction": "a new", "kc": "K5", "char_start": 27, "char_end": 30, "type": "M:DET"},
         {"orig": "like", "correction": "likes", "kc": "K4", "char_start": 41, "char_end": 45, "type": "R:VERB:SVA"}]


class LLM:
    """Qwen giả: ghi lại mọi lời gọi; trả `reply` (hoặc nhãn ý định khi được hỏi phân loại)."""

    def __init__(self, reply="Qwen giải thích.", label="knowledge"):
        self.reply, self.label, self.calls = reply, label, []

    def __call__(self, messages, max_new_tokens=320):
        self.calls.append(messages)
        return self.label if "ĐÚNG MỘT nhãn" in messages[-1]["content"] else self.reply


@pytest.fixture
def con(tmp_path):
    c = connect(tmp_path / "t.db")
    create_schema(c)
    load_graph(c, load_kcs(), load_edges())
    c.executemany("INSERT INTO exercise(kc,type,prompt,options,answer,difficulty,source) VALUES (?,?,?,?,?,?,?)",
                  [(k, "fix", f"wrong {k} {i}", None, json.dumps(f"Right {k} {i}."), 0.5, "{}")
                   for k in KCS if k != "K12" for i in range(6)])
    c.commit()
    save_diagnosis(c, "Lan", "text " * 160, dict(zip(load_criteria(), [3.5] * 6)), prompt="p")
    write_kb(c, load_cards_from_config(), [{"word": "borrow", "rank": 1880, "pos": ["verb"], "cefr": "A1",
                                            "cefr_by_pos": [], "definition_en": "to take and use something then give "
                                            "it back", "example_en": None, "forms": ["borrow", "borrowed"]}], [], {})
    return c


def _respond(con, q, llm=None, focus=None, answer_keys=(), mode="essay", objects=None):
    bot = ChatBot(llm=llm, cfg=SETTINGS["chat"])
    objs = edit_objects(TEXT, EDITS, KCS) if objects is None else objects
    return respond(q, mode=mode, user_id="Lan", context_text="Ngữ cảnh bài viết.", objects=objs, focus=focus,
                   history=[], summary=None, answer_keys=list(answer_keys), con=con,
                   index_all=build_index(con, SETTINGS, include_unreviewed=True), bot=bot, settings=SETTINGS,
                   rules=RULES)


def test_out_of_range_no_model(con):
    llm = LLM()
    r = _respond(con, "lỗi thứ 5 sai gì", llm)
    assert r.source == "template" and "3 lỗi" in r.text and llm.calls == [] and r.meta["out_of_range"]
    r = _respond(con, "lỗi thứ hai sai gì", llm, objects=[])
    assert "chưa có lỗi" in r.text and llm.calls == []


def test_about_error_uses_ref_and_kc_grounding(con):
    r = _respond(con, "lỗi thứ hai sai gì", LLM())
    assert r.meta["refs"] == {"n": 2} and r.meta["intent"] == "about_error" and r.focus == 2
    assert r.text.startswith("Chỗ sửa: thêm") is False and r.text.startswith("Chỗ sửa:")
    from src.chat.bot import PARAPHRASE_LABEL
    assert PARAPHRASE_LABEL in r.text and r.source == "llm"           # K5 không trong llm_explain_kcs: chỉ diễn đạt lại
    assert any("Mạo từ" in s["label"] or "mạo từ" in s["label"] for s in r.meta["sources"])


def test_explain_more_on_focus(con):
    llm = LLM()
    r = _respond(con, "mình chưa hiểu lỗi đó", llm, focus=1)
    assert r.meta["intent"] == "explain_more" and r.meta["refs"] == {"n": 1}
    assert any("'go' → 'goes'" in m["content"] for m in llm.calls[-1])


def test_about_error_without_target_asks_which(con):
    r = _respond(con, "sai ở đâu vậy", LLM())
    assert "lỗi số mấy" in r.text and "1. go → goes" in r.text


def test_knowledge_grounded_has_sources(con):
    r = _respond(con, "khi nào dùng mạo từ a an the", LLM())
    assert r.meta["intent"] == "knowledge" and r.meta["sources"] and "K5" in [s.get("kc") for s in r.meta["sources"]]
    assert LLM_LABEL not in r.text


def test_knowledge_ungrounded_labelled(con):
    r = _respond(con, "zzqx wwpt là gì", LLM())
    assert LLM_LABEL in r.text and "do mô hình sinh" in r.text and r.meta["sources"] == []


def test_offtopic_and_conversation_templates_no_model(con):
    llm = LLM()
    assert "tiếng Anh" in _respond(con, "dự báo thời tiết hôm nay", llm).text
    assert "Giao tiếp" in _respond(con, "mình muốn luyện nói", llm).text
    assert llm.calls == []


def test_similar_exercise_returns_drill_action(con):
    r = _respond(con, "cho mình bài tương tự lỗi số 2", LLM())
    assert r.meta["action"] == {"type": "drill", "kc": "K5"}


def test_example_uses_kc_pairs(con):
    r = _respond(con, "cho ví dụ khác về lỗi số 2", None)
    assert r.meta["intent"] == "example" and KCS["K5"]["example_wrong"] in r.text


@pytest.mark.parametrize("q", ["lỗi thứ hai sai gì", "chưa hiểu lỗi đó", "cho ví dụ", "cho mình bài tương tự",
                               "khi nào dùng mạo từ", "zzqx wwpt", "ờ thế còn cái kia", "luyện nói", "bóng đá"])
def test_no_llm_every_intent_answers(con, q):
    r = _respond(con, q, None, focus=1)
    assert r.text.strip() and r.source == "template"


def test_leak_replaced(con):
    r = _respond(con, "khi nào dùng mạo từ", LLM(reply="Đáp án là Secret answer here nhé."),
                 answer_keys=["Secret answer here"])
    assert "Secret answer here" not in r.text


def test_maybe_summarize_once_and_resume(con):
    llm = LLM(reply="- đã bàn lỗi 1")
    bot = ChatBot(llm=llm, cfg=SETTINGS["chat"])
    cfg = {**SETTINGS, "chat": {**SETTINGS["chat"], "summarize_after": 2, "history_turns": 1}}
    msgs = []
    for i in range(6):
        store.add_message(con, "Lan", "diagnose", "user", "free", f"hỏi {i}", essay_id=None)
        store.add_message(con, "Lan", "diagnose", "assistant", "free", f"đáp {i}", essay_id=None)
    msgs = store.thread(con, "Lan", "diagnose")
    maybe_summarize(con, "Lan", "essay:x", msgs, bot, cfg)
    mem = store.get_memory(con, "essay:x")
    assert mem["summary"] == "- đã bàn lỗi 1" and mem["summary_upto"] == msgs[-3]["id"]
    n = len(llm.calls)
    maybe_summarize(con, "Lan", "essay:x", msgs, bot, cfg)          # chưa đủ tin mới: không tóm tắt lại
    assert len(llm.calls) == n


def test_no_llm_note_on_model_intents(con):
    r = _respond(con, "lỗi thứ hai sai gì", None)
    assert "máy phục vụ" in r.text
    assert "máy phục vụ" not in _respond(con, "cho ví dụ về lỗi số 2", None).text     # ví dụ: không cần mô hình


def test_explicit_focus_targets_object(con):
    bot = ChatBot(llm=None, cfg=SETTINGS["chat"])
    r = respond("Vì sao “new” nên sửa thành “a new”?", mode="essay", user_id="Lan", context_text="x",
                objects=edit_objects(TEXT, EDITS, KCS), focus=2, focus_explicit=True, history=[], summary=None,
                answer_keys=[], con=con, index_all=build_index(con, SETTINGS, include_unreviewed=True), bot=bot,
                settings=SETTINGS, rules=RULES)
    assert r.meta["refs"] == {"n": 2} and r.meta["intent"] == "about_error"


def test_example_never_shows_pending_answer(con):
    from src.chat.context import example_for_kc
    q = "cho ví dụ về lỗi số 2"
    wrong, right = example_for_kc(con, "K5", seed=q)
    r = _respond(con, q, None, answer_keys=[right])
    assert right not in r.text


@pytest.mark.parametrize("q,label", [("the với a khác chỗ nào", "about_error"),
                                     ("mình chưa hiểu cách dùng mạo từ a an the", "knowledge")])
def test_no_error_on_screen_answers_as_knowledge(con, q, label):
    """Chưa có bài viết / bài luyện: câu bị xếp là hỏi về lỗi (luật hoặc Qwen) được trả lời như câu hỏi kiến thức."""
    r = _respond(con, q, LLM(label=label), objects=[], mode="tutor")
    assert r.meta["intent"] == "knowledge"
    assert "lỗi nào" not in r.text and r.meta["sources"]


def _respond_after(con, q, llm, focus):
    bot = ChatBot(llm=llm, cfg=SETTINGS["chat"])
    hist = [{"role": "user", "text": "lỗi thứ nhất sai gì"}, {"role": "assistant", "text": "Chỗ sửa: “go” → “goes”…"}]
    return respond(q, mode="essay", user_id="Lan", context_text="Ngữ cảnh bài viết.",
                   objects=edit_objects(TEXT, EDITS, KCS), focus=focus, history=hist, summary=None, answer_keys=[],
                   con=con, index_all=build_index(con, SETTINGS, include_unreviewed=True), bot=bot,
                   settings=SETTINGS, rules=RULES)


def test_followup_on_same_error_does_not_repeat_rule(con):
    r = _respond_after(con, "mình chưa hiểu lỗi đó", LLM(reply="Chủ ngữ “She” số ít nên “go” thành “goes”."), focus=1)
    assert r.meta["refs"] == {"n": 1} and LLM_LABEL in r.text
    assert "Quy tắc —" not in r.text and "Nguyên nhân thường gặp" not in r.text
    assert "“go” → “goes”" in r.text


def test_followup_without_model_keeps_full_template(con):
    r = _respond_after(con, "mình chưa hiểu lỗi đó", None, focus=1)
    assert "Quy tắc —" in r.text


def test_first_question_on_new_error_keeps_rule(con):
    r = _respond_after(con, "lỗi thứ hai sai gì", LLM(), focus=1)
    assert r.meta["refs"] == {"n": 2} and "Quy tắc —" in r.text


# --- câu hỏi thêm: nội dung đã kiểm, Qwen chỉ diễn đạt lại; giải thích tự do chỉ cho chat.llm_explain_kcs -----------
def _asked(llm):
    return [m[-1]["content"] for m in llm.calls if "ĐÚNG MỘT nhãn" not in m[-1]["content"]]


def test_tip_question_is_paraphrased_from_verified_content(con):
    from src.chat.bot import PARAPHRASE_LABEL
    llm = LLM(reply="Bạn nhớ: danh từ đếm được số ít cần mạo từ nhé.")
    r = _respond_after(con, "lỗi thứ hai có mẹo nào để nhớ không", llm, focus=1)
    asked = _asked(llm)
    assert len(asked) == 1 and "Nội dung đã kiểm" in llm.calls[-1][1]["content"] and KCS["K5"]["hint"] in llm.calls[-1][1]["content"]
    assert r.meta["followup"] == "tip" and r.meta["llm_role"] == "paraphrase" and r.source == "llm"
    assert PARAPHRASE_LABEL in r.text and "Bạn nhớ:" in r.text
    assert f"✗ {KCS['K5']['example_wrong']} → ✓ {KCS['K5']['example_right']}" in r.text    # ví dụ đã kiểm, nguyên văn


def test_failed_paraphrase_falls_back_to_verified_text(con):
    r = _respond_after(con, "lỗi thứ hai có mẹo nào để nhớ không", LLM(reply="Câu của bạn vẫn đúng mà."), focus=1)
    assert r.source == "template" and KCS["K5"]["hint"] in r.text and "vẫn đúng" not in r.text
    assert r.meta["vet"] == ["denial:vẫn đúng"]


def test_why_on_listed_kc_uses_narrow_explanation(con):
    assert SETTINGS["chat"]["llm_explain_kcs"] == ["K3", "K4", "K13"]
    llm = LLM(reply="Chủ ngữ “She” số ít nên “go” phải thành “goes”.")
    r = _respond_after(con, "sao lỗi đó lại sai", llm, focus=1)
    assert r.meta["llm_role"] == "explain" and LLM_LABEL in r.text and "“goes”" in r.text
    assert "không đưa ví dụ mới" in _asked(llm)[0]


def test_why_on_other_kc_paraphrases_rule_and_cause(con):
    from src.chat.bot import PARAPHRASE_LABEL
    llm = LLM(reply="Trước danh từ đếm được số ít cần có mạo từ.")
    r = _respond_after(con, "lỗi thứ hai sai gì", llm, focus=1)
    assert r.meta["llm_role"] == "paraphrase" and PARAPHRASE_LABEL in r.text and "Quy tắc —" in r.text
    assert KCS["K5"]["rule"] in llm.calls[-1][1]["content"]


def test_narrow_explanation_that_fails_vet_shows_template_only(con):
    r = _respond_after(con, "sao lỗi đó lại sai", LLM(reply="Bạn cần chú ý thời gian."), focus=1)   # không nhắc chữ bị sửa
    assert r.source == "template" and "Quy tắc —" in r.text and r.meta["vet"] == ["no_mention"]


def test_edit_without_kc_never_calls_model(con):
    edits = [{**EDITS[0], "kc": None, "type": "R:OTHER"}]
    llm = LLM()
    r = _respond(con, "lỗi thứ nhất sai gì", llm, objects=edit_objects(TEXT, edits, KCS))
    assert _asked(llm) == [] and r.source == "template" and "không thuộc kỹ năng nào" in r.text
