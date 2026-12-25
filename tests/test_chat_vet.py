"""Kiểm tra lời Qwen về một lỗi trước khi hiện: nhắc đúng chỗ sửa, không phủ nhận chỗ sửa, không dùng thuật ngữ ngữ pháp
ngoài nội dung đã kiểm của KC, bỏ ví dụ tự đặt."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.chat.vet import allowed_terms, load_vet_rules, vet

RULES = {"denials": ["vẫn đúng", "không sai", "không cần sửa"],
         "grammar_terms": ["mệnh đề phụ", "cụm động từ", "giới từ", "thì quá khứ đơn", "quá khứ đơn"]}
VERIFIED = "Quy tắc: việc đã xong trong quá khứ dùng quá khứ đơn. Giới từ chỉ thời gian: in, on, at."


def test_rules_file_has_denials_and_terms():
    r = load_vet_rules()
    assert "vẫn đúng" in r["denials"] and "mệnh đề phụ" in r["grammar_terms"]


def test_allowed_terms_are_the_listed_terms_found_in_verified_text():
    assert allowed_terms(VERIFIED, RULES) == {"giới từ", "quá khứ đơn"}


def test_vet_keeps_a_grounded_answer_and_strips_invented_examples():
    text = ("Câu kể chuyện đã xảy ra nên “is” phải đổi thành “was” (quá khứ đơn).\n"
            "Ví dụ: ✗ I go yesterday. ✓ I went yesterday.\n"
            "✗ She is here last week.")
    out, why = vet(text, "is", "was", VERIFIED, RULES)
    assert why == [] and out == "Câu kể chuyện đã xảy ra nên “is” phải đổi thành “was” (quá khứ đơn)."


def test_vet_rejects_term_outside_verified_text():
    out, why = vet("“is” → “was” vì đây là mệnh đề phụ chỉ thời gian.", "is", "was", VERIFIED, RULES)
    assert out is None and why == ["term:mệnh đề phụ"]


def test_vet_rejects_denial_of_the_edit():
    out, why = vet("Thật ra “is” vẫn đúng ở đây, sửa thành “was” cho tự nhiên hơn.", "is", "was", VERIFIED, RULES)
    assert out is None and "denial:vẫn đúng" in why


def test_vet_rejects_answer_that_never_mentions_the_edited_words():
    out, why = vet("Bạn cần chú ý thời gian của câu chuyện.", "is", "was", VERIFIED, RULES)
    assert out is None and why == ["no_mention"]


def test_vet_mention_check_is_case_and_accent_insensitive_and_handles_insertions():
    assert vet("Thêm “The” ở đầu câu cho rõ.", "", "the", VERIFIED, RULES)[1] == []
    assert vet("Bỏ “very” vì thừa.", "very", "", VERIFIED, RULES)[1] == []


def test_vet_rejects_when_only_examples_remain():
    out, why = vet("Ví dụ: ✗ I is. ✓ I was.", "is", "was", VERIFIED, RULES)
    assert out is None and why == ["empty"]


def test_verified_text_of_a_kc_comes_from_kc_yaml_and_its_reviewed_card():
    from src.chat.vet import verified_text
    k5 = verified_text("K5")
    assert "mạo từ" in allowed_terms(k5, load_vet_rules())
    assert verified_text("K99") == ""


def test_vet_can_skip_term_check_for_narrow_explanations():
    out, why = vet("“is” → “was” vì đây là mệnh đề phụ chỉ thời gian.", "is", "was", VERIFIED, RULES, check_terms=False)
    assert why == [] and out


def test_paraphrase_must_stay_inside_its_source():
    from src.chat.vet import vet_paraphrase
    src = "Mẹo: việc đã xong trong quá khứ dùng quá khứ đơn."
    assert vet_paraphrase("Chuyện đã xảy ra rồi thì dùng quá khứ đơn nhé.", src, RULES) == (
        "Chuyện đã xảy ra rồi thì dùng quá khứ đơn nhé.", [])
    assert vet_paraphrase("Dùng quá khứ đơn, vì đây là mệnh đề phụ.", src, RULES)[1] == ["term:mệnh đề phụ"]
    assert vet_paraphrase("Câu của bạn vẫn đúng.", src, RULES)[1] == ["denial:vẫn đúng"]
    assert vet_paraphrase("Ví dụ: ✗ I go. ✓ I went.", src, RULES) == (None, ["empty"])
