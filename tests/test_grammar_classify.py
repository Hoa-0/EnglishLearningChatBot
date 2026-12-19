"""Phân loại bài vào điểm ngữ pháp bằng luật (phần câu bị sửa + mã ERRANT + spaCy)."""
import pytest

from src.grammar.points import classify, edit_span


def fx(kc, wrong, right, errant=None):
    return {"kc": kc, "type": "fix", "prompt": wrong, "options": None, "answer": right,
            "source": {"corpus": "wi", "errant": errant} if errant else {"corpus": "wi"}}


CASES = [
    ("K3", "Water boiled at 100 degrees Celsius every time.", "Water boils at 100 degrees Celsius every time.", "R:VERB:TENSE", "tense_present_simple"),
    ("K3", "Last summer we go to Da Nang with our parents.", "Last summer we went to Da Nang with our parents.", "R:VERB:TENSE", "tense_past_simple"),
    ("K3", "I live in this city since 2018 with my family.", "I have lived in this city since 2018 with my family.", "R:VERB:TENSE", "tense_present_perfect"),
    ("K3", "When we arrived, the film already started.", "When we arrived, the film had already started.", "M:VERB:TENSE", "tense_past_perfect"),
    ("K3", "Look! The children play in the rain now.", "Look! The children are playing in the rain now.", "R:VERB:TENSE", "tense_continuous"),
    ("K3", "She said that she will call me the next day.", "She said that she would call me the next day.", "R:VERB:TENSE", "tense_future_modal"),
    ("K3", "This old bridge built in 1990 by the city.", "This old bridge was built in 1990 by the city.", "M:VERB:TENSE", "tense_passive"),
    ("K4", "There is many students in the library today.", "There are many students in the library today.", "R:VERB:SVA", "sva_be"),
    ("K4", "My brother work in a big hospital in Hanoi.", "My brother works in a big hospital in Hanoi.", "R:VERB:SVA", "sva_verb_s"),
    ("K5", "The money is not the most important thing in life.", "Money is not the most important thing in life.", "U:DET", "art_the"),
    ("K5", "My father is engineer at a big company.", "My father is an engineer at a big company.", "M:DET", "art_a_an"),
    ("K5", "It takes a hour to get there by bus.", "It takes an hour to get there by bus.", "R:DET", "art_a_an"),
    ("K5", "A sun rises in the east every morning.", "The sun rises in the east every morning.", "R:DET", "art_a_vs_the"),
    ("K5", "Please give me those book on the table.", "Please give me that book on the table.", "R:DET", "art_other_det"),
    ("K6", "She speaks English very good with her friends.", "She speaks English very well with her friends.", "R:ADV", "form_adj_adv"),
    ("K6", "He drives very careful on the busy road.", "He drives very carefully on the busy road.", "R:MORPH", "form_adj_adv"),
    ("K6", "Her succeed made her parents very proud.", "Her success made her parents very proud.", "R:MORPH", "form_word_class"),
    ("K6", "I borrowed my friend book yesterday afternoon.", "I borrowed my friend's book yesterday afternoon.", "M:NOUN:POSS", "form_possessive"),
    ("K6", "This test is more easy than the last one.", "This test is easier than the last one.", "R:ADJ:FORM", "form_comparison"),
    ("K8", "The meeting starts on 9 o'clock every Monday.", "The meeting starts at 9 o'clock every Monday.", "R:PREP", "prep_in_on_at"),
    ("K8", "It always depends of the weather in the mountains.", "It always depends on the weather in the mountains.", "R:PREP", "prep_after_verb"),
    ("K8", "She is very interested on classical music.", "She is very interested in classical music.", "R:PREP", "prep_after_adj"),
    ("K8", "There was a big increase of prices last year.", "There was a big increase in prices last year.", "R:PREP", "prep_after_noun"),
    ("K9", "Can you tell me where is the post office?", "Can you tell me where the post office is?", "R:WO", "wo_indirect_question"),
    ("K9", "She goes always to school by bike.", "She always goes to school by bike.", "R:WO", "wo_position"),
    ("K10", "I really enjoy to play badminton after school.", "I really enjoy playing badminton after school.", "R:VERB:FORM", "vform_to_ing"),
    ("K10", "These shoes are nice, but it is too expensive.", "These shoes are nice, but they are too expensive.", "R:PRON", "pron_personal"),
    ("K10", "The woman which lives next door is a doctor.", "The woman who lives next door is a doctor.", "R:PRON", "pron_relative"),
    ("K10", "If it will rain tomorrow, we will stay at home.", "If it rains tomorrow, we will stay at home.", None, "clause_conditional"),
    ("K13", "I have three brother and one sister at home.", "I have three brothers and one sister at home.", "R:NOUN:NUM", "num_countable"),
    ("K13", "She gave me some useful advices about the exam.", "She gave me some useful advice about the exam.", "R:NOUN:NUM", "num_uncountable"),
    ("K14", "Please turn of the lights when you leave.", "Please turn off the lights when you leave.", "R:PART", "phrasal_particle"),
]


@pytest.mark.parametrize("kc,wrong,right,errant,want", CASES, ids=[c[4] + "_" + str(i) for i, c in enumerate(CASES)])
def test_rule_per_point(kc, wrong, right, errant, want):
    assert classify(fx(kc, wrong, right, errant)) == want


def test_every_point_has_a_case():
    from src.grammar.points import points_by_id
    assert set(points_by_id()) == {c[4] for c in CASES}


def test_edit_span_basic():
    assert edit_span("She go to school.", "She goes to school.") == {"orig": ["go"], "cor": ["goes"], "start": 1, "end": 2}


def test_edit_span_identical_none():
    assert edit_span("She goes to school.", "she goes to school") is None


def test_choose_uses_wrong_option():
    ex = {"kc": "K5", "type": "choose", "prompt": "Chọn câu viết đúng.",
          "options": ["My father is an engineer at a big company.", "My father is engineer at a big company."],
          "answer": "My father is an engineer at a big company.", "source": {"errant": "M:DET"}}
    assert classify(ex) == "art_a_an"


def test_textbook_section_match():
    ex = {"kc": "K10", "type": "fill", "prompt": "If I (be) ___ rich, I would travel.", "options": None,
          "answer": ["were"], "source": {"book": "bissonnette", "section": "4.08 Conditional/Hypothetical Clauses"}}
    assert classify(ex) == "clause_conditional"


def test_no_wrong_sentence_falls_to_other():
    ex = {"kc": "K10", "type": "fill", "prompt": "She ___ here.", "options": None, "answer": ["lives"],
          "source": {"book": "bissonnette", "section": "9.99 Something Else"}}
    assert classify(ex) == "K10_other"


def test_choose_identical_after_normalize_other():
    ex = {"kc": "K5", "type": "choose", "prompt": "x", "options": ["The cat sat.", "the cat sat"],
          "answer": "The cat sat.", "source": {"errant": "M:DET"}}
    assert classify(ex) == "K5_other"


def test_non_grammar_kc_none():
    assert classify(fx("K2", "i like it", "I like it.", "R:ORTH")) is None


@pytest.mark.parametrize("wrong,right,errant,want", [
    ("I'm very exciting to visit the camp this summer.", "I'm very excited to visit the camp this summer.", "R:ADJ:FORM", "form_word_class"),
    ("The door was close when we arrived at the shop.", "The door was closed when we arrived at the shop.", "R:ADJ:FORM", "form_word_class"),
    ("It is the better restaurant in the whole city.", "It is the best restaurant in the whole city.", "R:ADJ:FORM", "form_comparison"),
    ("My sister is young than me by two years.", "My sister is younger than me by two years.", "R:ADJ:FORM", "form_comparison"),
])
def test_adj_form_participles_are_word_class(wrong, right, errant, want):
    assert classify(fx("K6", wrong, right, errant)) == want


@pytest.mark.parametrize("kc,wrong,right,errant,want", [
    ("K3", "Last year we have a great time at the beach.", "Last year we had a great time at the beach.", "R:VERB:TENSE", "tense_past_simple"),
    ("K10", "And apart from it, the food was cheap and good.", "And apart from that, the food was cheap and good.", "R:PRON", "pron_personal"),
    ("K10", "This is the book who I told you about yesterday.", "This is the book that I told you about yesterday.", "R:PRON", "pron_relative"),
    ("K8", "It is true teachers work very hard every day.", "It is true that teachers work very hard every day.", "M:PREP", "K8_other"),
    ("K8", "I want to visit at my grandmother next week.", "I want to visit my grandmother next week.", "U:PREP", "prep_after_verb"),
    ("K8", "We will meet at Monday morning near the school.", "We will meet on Monday morning near the school.", "R:PREP", "prep_in_on_at"),
    ("K8", "I was born 2005 in a small village.", "I was born in 2005 in a small village.", "M:PREP", "prep_in_on_at"),
])
def test_review_fixes_classify(kc, wrong, right, errant, want):
    assert classify(fx(kc, wrong, right, errant)) == want


# Luật bổ sung sau lần kiểm tay đầu (80%): câu tự viết, không lấy từ dữ liệu Cambridge.
CASES_V2 = [
    ("K8", "My new phone is much more expensive that my old phone.", "My new phone is much more expensive than my old phone.", "R:PREP", "K8_other"),
    ("K8", "In the future, most of people will work from home.", "In the future, most people will work from home.", "U:PREP", "K8_other"),
    ("K8", "We paid ten dollars each for to watch the film.", "We paid ten dollars each to watch the film.", "U:PREP", "K8_other"),
    ("K8", "She found a better job asking her old teacher for help.", "She found a better job by asking her old teacher for help.", "M:PREP", "K8_other"),
    ("K8", "Everyone on the team works very hard every day.", "Everyone in the team works very hard every day.", "R:PREP", "prep_in_on_at"),
    ("K8", "They were friends, so each of them could trust on the other.", "They were friends, so each of them could trust in the other.", "R:PREP", "prep_after_verb"),
    ("K8", "I am really looking forward for the summer holiday.", "I am really looking forward to the summer holiday.", "R:PREP", "prep_after_verb"),
    ("K3", "Many old houses in the town were destroyed every year by floods.", "Many old houses in the town are destroyed every year by floods.", "R:VERB:TENSE", "tense_present_simple"),
    ("K3", "The school has been opened in 1995 by the mayor.", "The school was opened in 1995 by the mayor.", "R:VERB:TENSE", "tense_past_simple"),
    ("K3", "Sometimes you had to wait for the bus for an hour.", "Sometimes you have to wait for the bus for an hour.", "R:VERB:TENSE", "tense_present_simple"),
    ("K10", "The plan has turn out to be very useful for us.", "The plan has turned out to be very useful for us.", "R:VERB:FORM", "K10_other"),
    ("K9", "We should take the early train or the late one?", "Should we take the early train or the late one?", "R:WO", "K9_other"),
    ("K14", "There was a campaign for repair the old bridge in town.", "There was a campaign to repair the old bridge in town.", "R:PART", "K14_other"),
]


@pytest.mark.parametrize("kc,wrong,right,errant,want", CASES_V2, ids=[f"v2_{i}_{c[4]}" for i, c in enumerate(CASES_V2)])
def test_rules_v2(kc, wrong, right, errant, want):
    assert classify(fx(kc, wrong, right, errant)) == want


def test_part_to_infinitive_relabelled_to_k10_is_to_ing_point():
    ex = fx("K10", "I just need a moment for finish my work.", "I just need a moment to finish my work.", "R:PART")
    assert classify(ex) == "vform_to_ing"


def test_part_to_preposition_relabelled_to_k8_is_prep_after_adj():
    ex = fx("K8", "She is capable to work without any help.", "She is capable of work without any help.", "R:PART")
    assert classify(ex) == "prep_after_adj"
