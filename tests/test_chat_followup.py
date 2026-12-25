"""Câu hỏi thêm về một lỗi: nhận dạng theo luật và câu trả lời dựng từ nội dung đã kiểm (không gọi mô hình)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.chat.followup import KINDS, followup_kind, render, verified_answer
from src.chat.intent import load_rules
from src.chat.refs import edit_objects
from src.config import load_kcs

KCS = {k["code"]: k for k in load_kcs()}
RULES = load_rules()
TEXT = "She go to school. I bought new laptop. He like it."
EDITS = [{"orig": "go", "correction": "goes", "kc": "K4", "char_start": 4, "char_end": 6, "type": "R:VERB:SVA"},
         {"orig": "new", "correction": "a new", "kc": "K5", "char_start": 27, "char_end": 30, "type": "M:DET"},
         {"orig": "like", "correction": "likes", "kc": "K4", "char_start": 41, "char_end": 45, "type": "R:VERB:SVA"}]
OBJS = edit_objects(TEXT, EDITS, KCS)


def test_kinds_are_recognised_by_rules_without_accents_or_case():
    assert set(KINDS) == {"tip", "practice", "severity", "alternative", "scope"}
    assert followup_kind("Có MẸO nào để nhớ không?", RULES) == "tip"
    assert followup_kind("Minh hay sai loi nay, nen luyen the nao?", RULES) == "practice"
    assert followup_kind("Lỗi này có nghiêm trọng không?", RULES) == "severity"
    assert followup_kind("Còn cách sửa khác không?", RULES) == "alternative"
    assert followup_kind("Quy tắc này áp dụng cho câu khác được không?", RULES) == "scope"
    assert followup_kind("Sao chỗ này lại sai?", RULES) is None


def test_tip_answer_uses_hint_and_cause_and_verified_examples():
    k4 = KCS["K4"]
    prose, pairs = verified_answer("tip", OBJS[0], OBJS)
    assert k4["hint"] in prose and k4["cause_vi"] in prose
    assert (k4["example_wrong"], k4["example_right"]) in pairs


def test_severity_answer_states_label_criterion_and_count_in_this_essay():
    prose, pairs = verified_answer("severity", OBJS[0], OBJS)
    assert "“go” → “goes”" in prose and KCS["K4"]["label_vi"] in prose and "2 chỗ" in prose and pairs == []


def test_alternative_and_scope_and_practice_and_why():
    alt, _ = verified_answer("alternative", OBJS[1], OBJS)
    assert "a new" in alt and KCS["K5"]["rule"] in alt
    scope, pairs = verified_answer("scope", OBJS[1], OBJS)
    assert KCS["K5"]["rule"] in scope and pairs
    prac, _ = verified_answer("practice", OBJS[1], OBJS)
    assert KCS["K5"]["hint"] in prac
    why, _ = verified_answer("why", OBJS[1], OBJS)
    assert KCS["K5"]["rule"] in why and KCS["K5"]["cause_vi"] in why


def test_render_appends_examples_verbatim():
    out = render("Ý chính.", [("He go.", "He goes.")])
    assert out == "Ý chính.\n\nVí dụ:\n- ✗ He go. → ✓ He goes."
    assert render("Ý chính.", []) == "Ý chính."


def test_verified_answers_never_contain_a_denial_phrase():
    from src.chat.vet import _norm, load_vet_rules
    denials = load_vet_rules()["denials"]
    from src.chat.refs import ChatObject
    objs = [ChatObject(n=1, kind="edit", kc=k, label="a → b", ctx={"orig": "a", "correction": "b",
                                                                  "corrected_sentence": "b."}) for k in KCS]
    for kind in (*KINDS, "why"):
        for o in objs:                                    # mọi KC: câu mẫu không được tự kích hoạt bộ chặn phủ nhận
            prose, _ = verified_answer(kind, o, objs)
            assert not [d for d in denials if _norm(d) in _norm(prose)], (kind, o.kc)
