"""MR7 bước 1: câu mô tả chỉnh sửa từ nhãn ERRANT và cách ChatBot dùng nó."""
from src.chat.bot import ASK_EXPLAIN, ASK_EXPLAIN_ESSAY, ASK_EXPLAIN_ESSAY_V1, ASK_EXPLAIN_V1, ChatBot
from src.chat.describe import describe_changes, describe_edit


def test_describe_operations():
    assert describe_edit("M:DET", "", "the") == "Loại lỗi (phân tích tự động): thiếu mạo từ / từ hạn định — cần thêm 'the'."
    assert describe_edit("U:PREP", "in", "") == "Loại lỗi (phân tích tự động): thừa giới từ — cần bỏ 'in'."
    assert "hòa hợp chủ ngữ" in describe_edit("R:VERB:SVA", "go", "goes") and "thay 'go' bằng 'goes'" in \
        describe_edit("R:VERB:SVA", "go", "goes")
    assert describe_edit("R:PUNCT", ", we", ". We").endswith("lỗi dấu câu — thay ', we' bằng '. We'.")
    assert "chính tả" in describe_edit("R:SPELL", "forcast", "forecast")
    assert describe_edit("M:PUNCT", "know", "know,").endswith("thiếu dấu câu — sửa 'know' thành 'know,'.")


def test_describe_without_errant_infers_operation():
    assert "thiếu từ — cần thêm 'to'" in describe_edit(None, "", "to")
    assert "dùng sai từ — thay 'however' bằng 'but'" in describe_edit(None, "however", "but")
    assert describe_changes(None, []) is None
    assert "'a … b'" in describe_changes("R:OTHER", [("a", "x"), ("b", "y")])


class Echo:
    def __init__(self):
        self.msgs = None

    def __call__(self, msgs, max_new_tokens=0):
        self.msgs = msgs
        return "ok"


def _ctx():
    return {"kc": "K4", "kc_name": "Hòa hợp", "description": "", "rule": "r", "type_vi": "Sửa câu", "prompt": "She go.",
            "options": None, "reveal": True, "answer_text": "She go.", "correct": False, "key_text": "She goes.",
            "changes": [("go", "goes")], "op_text": None, "etype": "R:VERB:SVA", "example": None,
            "wrong_sentence": "She go.", "key_values": ["She goes."]}


def test_bot_version_switches_prompt():
    llm = Echo()
    ChatBot(llm, {"chat": {"explain_version": 0}}).explain(_ctx())
    assert llm.msgs[-1]["content"] == ASK_EXPLAIN and "Loại lỗi (phân tích" not in llm.msgs[1]["content"]
    ChatBot(llm, {"chat": {"explain_version": 1}}).explain(_ctx())
    assert llm.msgs[-1]["content"] == ASK_EXPLAIN_V1 and "hòa hợp chủ ngữ" in llm.msgs[1]["content"]
    essay = {"sentence": "She go.", "orig": "go", "correction": "goes", "corrected_sentence": "She goes.", "kc": "K4",
             "kc_name": "Hòa hợp", "label": "x", "rule": "r", "cause": "c", "example": None, "etype": "R:VERB:SVA"}
    ChatBot(llm, {"chat": {"explain_version": 1, "llm_explain_kcs": ["K4"]}}).explain_essay(essay)
    assert llm.msgs[-1]["content"] == ASK_EXPLAIN_ESSAY_V1 and "thay 'go' bằng 'goes'" in llm.msgs[1]["content"]


CARDS = {"K4": {"kc": "K4", "title": "Hòa hợp chủ ngữ", "points": ["Ngôi ba số ít thêm -s."],
                "pairs": [{"wrong": "a", "right": "b", "explanation": None},
                          {"wrong": "He go.", "right": "He goes.", "explanation": "He là ngôi ba số ít."}]}}


def test_card_grounding_uses_points_and_explained_pairs():
    from src.chat.bot import card_grounding
    g = card_grounding("K4", CARDS)
    assert g.startswith("Kiến thức đã kiểm (Hòa hợp chủ ngữ):") and "- Ngôi ba số ít thêm -s." in g
    assert "He go. → He goes.: He là ngôi ba số ít." in g and "a → b" not in g
    assert card_grounding("K9", CARDS) is None and card_grounding(None, CARDS) is None


def test_bot_version3_adds_card_only_for_known_kc():
    from src.chat.bot import ASK_EXPLAIN_ESSAY_V3, ASK_EXPLAIN_V3
    llm = Echo()
    ChatBot(llm, {"chat": {"explain_version": 3}}, cards=CARDS).explain(_ctx())
    assert llm.msgs[-1]["content"] == ASK_EXPLAIN_V3 and "Kiến thức đã kiểm" in llm.msgs[1]["content"]
    assert "Loại lỗi (phân tích" not in llm.msgs[1]["content"]
    essay = {"sentence": "She go.", "orig": "go", "correction": "goes", "corrected_sentence": "She goes.", "kc": "K9",
             "kc_name": "x", "label": "x", "rule": "r", "cause": "c", "example": None, "etype": None}
    ChatBot(llm, {"chat": {"explain_version": 3, "llm_explain_kcs": ["K4", "K9"]}}, cards=CARDS).explain_essay(essay)
    assert llm.msgs[-1]["content"] == ASK_EXPLAIN_ESSAY and "Kiến thức đã kiểm" not in llm.msgs[1]["content"]
    ChatBot(llm, {"chat": {"explain_version": 3, "llm_explain_kcs": ["K4", "K9"]}}, cards=CARDS).explain_essay(
        {**essay, "kc": "K4"})
    assert llm.msgs[-1]["content"] == ASK_EXPLAIN_ESSAY_V3


def test_real_cards_cover_all_kcs():
    from src.chat.bot import _reviewed_cards
    assert len(_reviewed_cards()) == 14
