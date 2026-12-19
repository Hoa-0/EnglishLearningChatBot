import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.bank.m2 import (
    apply_edits,
    build_connective_rule,
    build_errant_map,
    detokenize,
    parse_m2,
    single_error_variants,
    split_type,
)

# 3 câu M2 viết tay: một lỗi, nhiều lỗi (kèm một lỗi OTHER và một chỉnh sửa của người gán 1), không lỗi.
M2_TEXT = """\
S He go to school every day .
A 1 2|||R:VERB:SVA|||goes|||REQUIRED|||-NONE-|||0

S I am student and I live here since 2020 , my freind say .
A 2 2|||M:DET|||a|||REQUIRED|||-NONE-|||0
A 5 6|||R:VERB:TENSE|||have lived|||REQUIRED|||-NONE-|||0
A 9 10|||R:PUNCT|||.|||REQUIRED|||-NONE-|||0
A 10 11|||R:ORTH|||My|||REQUIRED|||-NONE-|||0
A 11 12|||R:SPELL|||friend|||REQUIRED|||-NONE-|||0
A 12 13|||R:OTHER|||says so|||REQUIRED|||-NONE-|||0
A 2 2|||M:DET|||the|||REQUIRED|||-NONE-|||1

S This sentence is fine .
A -1 -1|||noop|||-NONE-|||REQUIRED|||-NONE-|||0
"""

KCS = [
    {"code": "K1", "errant": ["SPELL"]},
    {"code": "K2", "errant": ["PUNCT", "ORTH"]},
    {"code": "K3", "errant": ["VERB:TENSE"]},
    {"code": "K4", "errant": ["VERB:SVA", "NOUN:NUM"]},
    {"code": "K5", "errant": ["DET"]},
    {"code": "K12", "errant": []},
]


def test_parse_keeps_only_annotator_zero_and_drops_noop():
    sents = parse_m2(M2_TEXT.splitlines())
    assert len(sents) == 3
    assert sents[0].tokens == ["He", "go", "to", "school", "every", "day", "."]
    assert [(e.start, e.end, e.etype, e.correction) for e in sents[0].edits] == [(1, 2, "R:VERB:SVA", "goes")]
    assert len(sents[1].edits) == 6                 # bỏ chỉnh sửa của người gán 1
    assert sents[2].edits == []                     # noop bị bỏ


def test_parse_records_sentence_index():
    sents = parse_m2(M2_TEXT.splitlines())
    assert [s.index for s in sents] == [0, 1, 2]


def test_deletion_has_empty_correction():
    sents = parse_m2(["S a b c", "A 1 2|||U:DET||||||REQUIRED|||-NONE-|||0", ""])
    assert sents[0].edits[0].correction == ""
    assert apply_edits(sents[0].tokens, sents[0].edits) == ["a", "c"]


def test_split_type():
    assert split_type("R:VERB:TENSE") == ("R", "VERB:TENSE")
    assert split_type("M:DET") == ("M", "DET")
    assert split_type("UNK") == (None, "UNK")


def test_build_errant_map():
    m = build_errant_map(KCS)
    assert m["VERB:SVA"] == "K4" and m["NOUN:NUM"] == "K4"
    assert m["ORTH"] == "K2"
    assert "OTHER" not in m


def test_apply_edits_with_insert_and_multiword_replacement():
    sents = parse_m2(M2_TEXT.splitlines())
    fixed = apply_edits(sents[1].tokens, sents[1].edits)
    assert detokenize(fixed) == "I am a student and I have lived here since 2020. My friend says so."


def test_apply_two_inserts_at_same_position_keeps_order():
    sents = parse_m2([
        "S go home",
        "A 0 0|||M:PRON|||I|||REQUIRED|||-NONE-|||0",
        "A 0 0|||M:VERB|||want to|||REQUIRED|||-NONE-|||0",
        "",
    ])
    assert apply_edits(sents[0].tokens, sents[0].edits) == ["I", "want", "to", "go", "home"]


def test_detokenize():
    assert detokenize(["Hello", ",", "I", "do", "n't", "know", "it", "'s", "John", "'s", "."]) == \
        "Hello, I don't know it's John's."
    assert detokenize(["He", "said", "(", "yes", ")", "!"]) == "He said (yes)!"


def test_detokenize_rejoins_contraction_missing_apostrophe():
    # người học viết "dont", "wont"; M2 tách thành "do nt", "wo nt"
    assert detokenize(["I", "do", "nt", "know", "."]) == "I dont know."
    assert detokenize(["It", "wo", "nt", "be", "easy"]) == "It wont be easy"
    assert detokenize(["They", "Did", "NT", "go"]) == "They DidNT go"


def test_detokenize_rejoins_bare_s_and_m_fragments():
    # "its" -> "it s", "Im" -> "I m" sau khi tách token
    assert detokenize(["it", "s", "implementation", "runs"]) == "its implementation runs"
    assert detokenize(["I", "m", "very", "happy", "."]) == "Im very happy."
    assert detokenize(["5", "m", "long"]) == "5 m long"


def test_detokenize_pairs_double_quotes():
    toks = ["He", "asked", '"', "Did", "you", "like", "it", "?", '"', "and", "left", "."]
    assert detokenize(toks) == 'He asked "Did you like it?" and left.'
    assert detokenize(['"', "A", '"', "or", '"', "B", '"']) == '"A" or "B"'


def test_detokenize_joins_hyphen_between_letters():
    assert detokenize(["the", "above", "-", "mentioned", "points"]) == "the above-mentioned points"
    assert detokenize(["pages", "10", "-", "12"]) == "pages 10 - 12"


def test_real_kc_config_maps_contr_and_noun_poss():
    from src.config import load_kcs
    m = build_errant_map(load_kcs())
    assert m["CONTR"] == "K2"
    assert m["NOUN:POSS"] == "K6"


def test_single_error_variant_for_one_error_sentence():
    sents = parse_m2(M2_TEXT.splitlines())
    vs = single_error_variants(sents[0], build_errant_map(KCS))
    assert len(vs) == 1
    v = vs[0]
    assert (v.kc, v.label, v.op) == ("K4", "VERB:SVA", "R")
    assert v.wrong == "He go to school every day."
    assert v.correct == "He goes to school every day."


def test_single_error_variants_keep_only_target_error():
    sents = parse_m2(M2_TEXT.splitlines())
    vs = {v.label: v for v in single_error_variants(sents[1], build_errant_map(KCS))}
    # OTHER không thuộc KC nào nên không sinh biến thể, nhưng vẫn được áp vào câu
    assert set(vs) == {"DET", "VERB:TENSE", "PUNCT", "ORTH", "SPELL"}
    correct = "I am a student and I have lived here since 2020. My friend says so."
    assert all(v.correct == correct for v in vs.values())
    assert vs["VERB:TENSE"].wrong == "I am a student and I live here since 2020. My friend says so."
    assert vs["DET"].wrong == "I am student and I have lived here since 2020. My friend says so."
    assert vs["SPELL"].wrong == "I am a student and I have lived here since 2020. My freind says so."
    assert vs["DET"].kc == "K5" and vs["SPELL"].kc == "K1"


def test_no_variants_for_correct_sentence():
    sents = parse_m2(M2_TEXT.splitlines())
    assert single_error_variants(sents[2], build_errant_map(KCS)) == []


# --- gán lại lỗi từ nối sang KC từ nối -----------------------------------
KCS_CONN = [
    {"code": "K7", "errant": ["NOUN", "VERB", "ADJ", "ADV"]},
    {"code": "K8", "errant": ["PREP", "PART"]},
    {"code": "K11", "errant": ["CONJ"],
     "connectives": ["however", "nevertheless", "although", "despite", "because", "moreover", "in addition",
                     "therefore", "but"],
     "connective_from": ["ADV", "PREP", "OTHER", "CONJ"],
     "connective_synonyms": [["moreover", "in addition"], ["however", "nevertheless"]]},
]


def _variants_for(tokens: str, edit_line: str):
    sents = parse_m2([f"S {tokens}", f"A {edit_line}", ""])
    rule = build_connective_rule(KCS_CONN)
    return single_error_variants(sents[0], build_errant_map(KCS_CONN), rule)


def test_build_connective_rule():
    rule = build_connective_rule(KCS_CONN)
    assert rule.kc == "K11"
    assert "however" in rule.words and "in addition" in rule.words
    assert rule.labels == {"ADV", "PREP", "OTHER", "CONJ"}
    assert rule.same_group("Moreover", "in addition")
    assert not rule.same_group("however", "but")
    assert build_connective_rule(KCS) is None          # không KC nào khai báo connectives


def test_synonym_not_in_connectives_raises():
    bad = [dict(KCS_CONN[-1], connective_synonyms=[["however", "nonetheless"]])]
    with pytest.raises(ValueError, match="nonetheless"):
        build_connective_rule(bad)


def test_adv_connective_replacement_goes_to_k11():
    vs = _variants_for("It rained ; therefore we went out .", "3 4|||R:ADV|||however|||REQUIRED|||-NONE-|||0")
    assert [(v.kc, v.relabel, v.etype) for v in vs] == [("K11", "connective", "R:ADV")]


def test_synonym_swap_is_dropped():
    # đổi giữa hai từ nối cùng nghĩa, cùng vai trò ngữ pháp: câu "sai" thực ra không sai
    assert _variants_for("Moreover , the food was cold .", "0 1|||R:OTHER|||In addition|||REQUIRED|||-NONE-|||0") == []
    assert _variants_for("It rained . Nevertheless , we went out .",
                         "3 4|||R:ADV|||However|||REQUIRED|||-NONE-|||0") == []


def test_cross_group_replacement_is_kept():
    vs = _variants_for("It is cheap , however it is ugly .", "3 4|||R:ADV|||but|||REQUIRED|||-NONE-|||0")
    assert [(v.kc, v.relabel) for v in vs] == [("K11", "connective")]


def test_missing_or_unnecessary_connective_is_not_a_synonym_swap():
    vs = _variants_for("Moreover , the food was cold .", "0 2|||U:OTHER||||||REQUIRED|||-NONE-|||0")
    assert [v.kc for v in vs] == ["K11"]


def test_prep_connective_replacement_goes_to_k11():
    vs = _variants_for("Despite it was late , we went out .", "0 1|||R:PREP|||Although|||REQUIRED|||-NONE-|||0")
    assert [(v.kc, v.relabel) for v in vs] == [("K11", "connective")]


def test_other_connective_replacement_is_now_kept_as_k11():
    vs = _variants_for("Although , the food was cold .", "0 1|||R:OTHER|||However|||REQUIRED|||-NONE-|||0")
    assert [(v.kc, v.relabel) for v in vs] == [("K11", "connective")]


def test_missing_connective_goes_to_k11():
    vs = _variants_for("I stayed home I was ill .", "3 3|||M:PREP|||because|||REQUIRED|||-NONE-|||0")
    assert [(v.kc, v.relabel) for v in vs] == [("K11", "connective")]


def test_trailing_comma_in_correction_is_ignored():
    vs = _variants_for("It rained . Therefore we went out .", "3 4|||R:ADV|||However ,|||REQUIRED|||-NONE-|||0")
    assert [v.kc for v in vs] == ["K11"]


def test_non_connective_side_keeps_original_kc():
    # chỉ một phía là từ nối -> không gán lại
    vs = _variants_for("I like it , however it is expensive .", "4 5|||R:ADV|||whatever|||REQUIRED|||-NONE-|||0")
    assert [(v.kc, v.relabel) for v in vs] == [("K7", None)]
    vs = _variants_for("It is bigger then mine .", "3 4|||R:OTHER|||than|||REQUIRED|||-NONE-|||0")
    assert vs == []                                      # OTHER, không phải từ nối -> vẫn bỏ


def test_label_outside_connective_from_is_not_relabelled():
    vs = _variants_for("I went , alrough it was late .", "3 4|||R:SPELL|||although|||REQUIRED|||-NONE-|||0")
    assert vs == []                                      # SPELL không có trong KCS_CONN -> không KC
    kcs = KCS_CONN + [{"code": "K1", "errant": ["SPELL"]}]
    sents = parse_m2(["S I went , alrough it was late .", "A 3 4|||R:SPELL|||although|||REQUIRED|||-NONE-|||0", ""])
    vs = single_error_variants(sents[0], build_errant_map(kcs), build_connective_rule(kcs))
    assert [(v.kc, v.relabel) for v in vs] == [("K1", None)]


def test_real_config_connectives():
    from src.config import load_kcs
    rule = build_connective_rule(load_kcs())
    assert rule.kc == "K11"
    assert {"however", "although", "despite", "therefore"} <= rule.words
    # từ đa nghĩa bị loại: "not yet", "since 2020", "eat fish instead" không phải từ nối
    assert not ({"and", "or", "so", "then", "also", "if", "whether", "since", "yet", "instead"} & rule.words)
    assert not ({"SPELL", "ORTH", "PUNCT", "MORPH"} & rule.labels)
    # đồng nghĩa: cùng nghĩa và cùng vai trò ngữ pháp
    assert rule.same_group("moreover", "in addition") and rule.same_group("besides", "in addition")
    assert rule.same_group("nevertheless", "however") and rule.same_group("although", "even though")
    # khác vai trò ngữ pháp hoặc dùng sai nghĩa -> lỗi thật, không gom
    assert not rule.same_group("however", "but")              # comma splice
    assert not rule.same_group("although", "however")         # liên từ phụ thuộc vs trạng từ
    assert not rule.same_group("despite", "although")         # giới từ vs liên từ
    assert not rule.same_group("on the contrary", "in contrast")


def test_sentence_with_unk_is_skipped():
    # UNK: người gán thấy lỗi nhưng không sửa được -> không biết câu đúng, bỏ cả câu
    sents = parse_m2([
        "S He go there yesterday blah .",
        "A 1 2|||R:VERB:SVA|||goes|||REQUIRED|||-NONE-|||0",
        "A 4 5|||UNK|||blah|||REQUIRED|||-NONE-|||0",
        "",
    ])
    assert single_error_variants(sents[0], build_errant_map(KCS)) == []


# --- kc_of_edit: gán KC cho một chỉnh sửa, dùng chung cho kho bài (ngày 3) và chẩn đoán (MR1) ----------
def test_kc_of_edit_plain_label():
    from src.bank.m2 import Edit, kc_of_edit
    toks = "He go home .".split()
    assert kc_of_edit(Edit(1, 2, "R:VERB:SVA", "goes"), toks, build_errant_map(KCS), None) == ("K4", None)


def test_kc_of_edit_unmapped_or_unk_is_none():
    from src.bank.m2 import Edit, kc_of_edit
    toks = "It is bigger then mine .".split()
    assert kc_of_edit(Edit(3, 4, "R:OTHER", "than"), toks, build_errant_map(KCS), None) is None
    assert kc_of_edit(Edit(3, 4, "UNK", "than"), toks, build_errant_map(KCS), None) is None


def test_kc_of_edit_connective_relabel_and_synonym_swap():
    from src.bank.m2 import Edit, kc_of_edit
    rule = build_connective_rule(KCS_CONN)
    emap = build_errant_map(KCS_CONN)
    toks = "It rained ; therefore we went out .".split()
    assert kc_of_edit(Edit(3, 4, "R:ADV", "however"), toks, emap, rule) == ("K11", "connective")
    toks2 = "Moreover , the food was cold .".split()
    assert kc_of_edit(Edit(0, 1, "R:OTHER", "In addition"), toks2, emap, rule) is None   # đổi đồng nghĩa


# --- "to" trước động từ (ERRANT gắn PART) không phải cụm động từ ---------------------------------
KCS_PART = [
    {"code": "K8", "errant": ["PREP", "PART:to_prep"]},
    {"code": "K10", "errant": ["VERB:FORM", "PART:to_inf"]},
    {"code": "K14", "errant": ["PART"]},
]


def test_kc_of_edit_part_to_infinitive_goes_to_infinitive_kc():
    from src.bank.m2 import Edit, kc_of_edit
    emap = build_errant_map(KCS_PART)
    toks = "I need a moment for do work .".split()
    assert kc_of_edit(Edit(3, 4, "R:PART", "to"), toks, emap, None) == ("K10", "to_infinitive")
    toks2 = "I was lucky enough have it .".split()
    assert kc_of_edit(Edit(4, 4, "M:PART", "to"), toks2, emap, None) == ("K10", "to_infinitive")
    toks3 = "You must to go now .".split()
    assert kc_of_edit(Edit(2, 3, "U:PART", ""), toks3, emap, None) == ("K10", "to_infinitive")


def test_kc_of_edit_part_to_preposition_goes_to_preposition_kc():
    from src.bank.m2 import Edit, kc_of_edit
    emap = build_errant_map(KCS_PART)
    toks = "She is capable to work alone .".split()
    assert kc_of_edit(Edit(3, 4, "R:PART", "of"), toks, emap, None) == ("K8", "dependent_preposition")


def test_kc_of_edit_real_particle_stays_phrasal_verb():
    from src.bank.m2 import Edit, kc_of_edit
    emap = build_errant_map(KCS_PART)
    toks = "We will take over the problem .".split()
    assert kc_of_edit(Edit(3, 4, "R:PART", "on"), toks, emap, None) == ("K14", None)
    toks2 = "Please fill this form .".split()
    assert kc_of_edit(Edit(2, 2, "M:PART", "in"), toks2, emap, None) == ("K14", None)


def test_kc_of_edit_part_to_without_relabel_keys_keeps_part_kc():
    from src.bank.m2 import Edit, kc_of_edit
    emap = build_errant_map([{"code": "K14", "errant": ["PART"]}])
    toks = "I need a moment for do work .".split()
    assert kc_of_edit(Edit(3, 4, "R:PART", "to"), toks, emap, None) == ("K14", None)
