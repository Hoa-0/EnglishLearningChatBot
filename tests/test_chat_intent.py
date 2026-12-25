"""Nhận diện ý định câu hỏi: luật từ khóa trước, Qwen sau, mặc định là câu hỏi kiến thức."""
import pytest

from src.chat.bot import ChatBot
from src.chat.intent import INTENTS, classify, classify_rules, load_rules

RULES = load_rules()


@pytest.mark.parametrize("q,intent", [
    ("Hôm nay thời tiết thế nào?", "off_topic"),
    ("hom nay thoi tiet the nao", "off_topic"),
    ("Mình muốn luyện nói tiếng Anh", "conversation"),
    ("Cho mình bài tương tự để luyện", "similar_exercise"),
    ("cho minh bai tuong tu", "similar_exercise"),
    ("Cho mình một ví dụ khác", "example"),
    ("cho vi du", "example"),
    ("Mình chưa hiểu, giải thích thêm được không?", "explain_more"),
    ("Sao chỗ này lại sai?", "about_error"),
    ("Khi nào dùng hiện tại hoàn thành?", "knowledge"),
    ("avoid nghĩa là gì", "knowledge"),
])
def test_rules_each_intent(q, intent):
    assert classify_rules(q, False, RULES) == intent


def test_priority():
    assert classify_rules("cho ví dụ bài tập tương tự", False, RULES) == "similar_exercise"


def test_ref_defaults_to_about_error():
    assert classify_rules("lỗi thứ hai thì sao", True, RULES) == "about_error"
    assert classify_rules("lỗi thứ hai thì sao", False, RULES) is None


class Bot:
    def __init__(self, reply, llm=True):
        self.reply, self.llm = reply, (object() if llm else None)

    def classify_intent(self, question):
        return self.reply


def test_llm_fallback():
    assert classify("ờ thế còn cái kia", False, Bot("example"), RULES) == ("example", "llm")
    assert classify("ờ thế còn cái kia", False, Bot(None), RULES) == ("knowledge", "default")


def test_no_llm_default():
    assert classify("ờ thế còn cái kia", False, Bot("example", llm=False), RULES) == ("knowledge", "default")


def test_rules_yaml_has_all_intents():
    assert set(RULES) == set(INTENTS) | {"learning_cues", "followup_kinds"} and all(RULES[i] for i in INTENTS)
    assert all(RULES["followup_kinds"].values())


def test_load_rules_skips_non_intent_keys(tmp_path):
    p = tmp_path / "rules.yaml"
    p.write_text("example: [ví dụ]\nlearning_cues: [tiếng anh]\nquery_stopwords: [là, gì]\nfoo: [bar]\n",
                 encoding="utf-8")
    assert load_rules(p) == {"example": ["vi du"], "learning_cues": ["tieng anh"], "followup_kinds": {}}


def test_chatbot_classify_intent_parses_label():
    class LLM:
        def __init__(self, out):
            self.out = out

        def __call__(self, msgs, max_new_tokens=320):
            return self.out
    assert ChatBot(llm=LLM("example\n"), cfg={}).classify_intent("x") == "example"
    assert ChatBot(llm=LLM("Nhãn: similar_exercise."), cfg={}).classify_intent("x") == "similar_exercise"
    assert ChatBot(llm=LLM("không rõ"), cfg={}).classify_intent("x") is None
    assert ChatBot(llm=None, cfg={}).classify_intent("x") is None
