import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.bank.m2 import Edit, build_connective_rule, build_errant_map, parse_m2
from src.config import load_kcs, load_settings
from src.diagnosis.evaluate import errant_edits, prf, score_corpus
from src.diagnosis.kc import Diagnoser, adjust_mastery, error_rates
from src.diagnosis.pairs import sentence_pair

KCS = load_kcs()
EMAP = build_errant_map(KCS)
RULE = build_connective_rule(KCS)
CFG = load_settings()


@pytest.fixture(scope="module")
def annotator():
    import errant
    return errant.load("en")


# --- cặp câu huấn luyện ---------------------------------------------------------
def test_sentence_pair_applies_all_edits_and_detokenizes():
    (s,) = parse_m2(["S He go to school .", "A 1 2|||R:VERB:SVA|||goes|||REQUIRED|||-NONE-|||0", ""])
    assert sentence_pair(s) == ("He go to school.", "He goes to school.")


def test_sentence_pair_keeps_correct_sentence_and_drops_unk():
    ok, unk = parse_m2(["S It is fine .", "A -1 -1|||noop|||-NONE-|||REQUIRED|||-NONE-|||0", "",
                        "S It blah .", "A 1 2|||UNK|||blah|||REQUIRED|||-NONE-|||0", ""])
    assert sentence_pair(ok) == ("It is fine.", "It is fine.")
    assert sentence_pair(unk) is None


# --- chấm F0.5 theo ERRANT ------------------------------------------------------------
def test_prf():
    assert prf(2, 1, 2) == pytest.approx((2 / 3, 0.5, (1.25 * 2 / 3 * 0.5) / (0.25 * 2 / 3 + 0.5)))
    assert prf(0, 0, 0) == (1.0, 1.0, 1.0)            # không có gì để sửa và không sửa gì


def test_errant_edits_on_gold_tokenisation(annotator):
    toks = "He go to school yesterday .".split()
    edits = errant_edits(annotator, toks, "He went to school yesterday.")
    assert [(e.start, e.end, e.correction, e.etype) for e in edits] == [(1, 2, "went", "R:VERB:TENSE")]


def test_score_corpus_overall_and_per_kc():
    toks = "He go to school and buy a apple .".split()
    gold = [Edit(1, 2, "R:VERB:TENSE", "went"), Edit(5, 6, "R:VERB:TENSE", "bought"), Edit(6, 7, "R:DET", "an")]
    sys_ = [Edit(1, 2, "R:VERB:TENSE", "went"), Edit(6, 7, "R:DET", "the")]   # 1 đúng, 1 sửa sai mạo từ
    res = score_corpus([(toks, gold, sys_)], EMAP, RULE)
    assert (res["overall"]["tp"], res["overall"]["fp"], res["overall"]["fn"]) == (1, 1, 2)
    assert (res["per_kc"]["K3"]["tp"], res["per_kc"]["K3"]["fn"]) == (1, 1)
    assert (res["per_kc"]["K5"]["fp"], res["per_kc"]["K5"]["fn"]) == (1, 1)
    assert res["per_kc"]["K3"]["precision"] == 1.0 and res["per_kc"]["K5"]["precision"] == 0.0


# --- chẩn đoán theo KC --------------------------------------------------------------------
class FakeCorrector:
    def __init__(self, fixes):
        self.fixes = fixes

    def __call__(self, sents):
        return [self.fixes.get(s, s) for s in sents]


def test_diagnoser_counts_errors_per_kc(annotator):
    text = "He go to school yesterday. I buy a apple. The weather is nice today."
    fixes = {"He go to school yesterday.": "He went to school yesterday.",
             "I buy a apple.": "I bought an apple."}
    d = Diagnoser(FakeCorrector(fixes), annotator, EMAP, RULE).diagnose(text)
    assert d["n_words"] == 14                              # 5 + 4 + 5 từ
    assert d["counts"]["K3"] == 2 and d["counts"]["K5"] == 1
    assert d["n_sentences"] == 3


def test_error_rates_per_100_words():
    assert error_rates({"K3": 3, "K5": 1}, 150) == pytest.approx({"K3": 2.0, "K5": 1 / 1.5})


def test_adjust_mastery_only_for_kcs_with_enough_precision():
    m0 = {k["code"]: 0.5 for k in KCS}
    precision = {"K3": 0.7, "K5": 0.3}                        # K5 kém tin cậy -> giữ nguyên
    m = adjust_mastery(m0, {"K3": 4.0, "K5": 4.0}, precision, CFG)
    a = CFG["diagnosis"]["alpha"]
    assert m["K3"] == pytest.approx(0.5 - a * 4.0 / 10) and m["K5"] == 0.5
    assert m["K4"] == 0.5                                    # cùng tiêu chí grammar nhưng không có lỗi
    assert all(CFG["mastery"]["init_min"] <= v <= CFG["mastery"]["init_max"] for v in m.values())


def test_adjust_mastery_clamped():
    m0 = {k["code"]: 0.3 for k in KCS}
    m = adjust_mastery(m0, {"K3": 50.0}, {"K3": 0.9}, CFG)
    assert m["K3"] == CFG["mastery"]["init_min"]


# --- tách token câu gốc bằng spaCy, vị trí ký tự ---------------------------------------
P1_TEXT = "She go to school, and she don't like it. My sister's friend is well-known."
P1_FIXES = {"She go to school, and she don't like it.": "She goes to school, and she doesn't like it."}


def test_diagnose_tokenises_source(annotator):
    d = Diagnoser(FakeCorrector(P1_FIXES), annotator, EMAP, RULE).diagnose(P1_TEXT)
    pairs = {(e["orig"], e["correction"], e["kc"]) for e in d["edits"]}
    assert ("go", "goes", "K4") in pairs and ("do", "does", "K4") in pairs   # spaCy tách don't = do + n't
    assert all(e["orig"] != e["correction"] for e in d["edits"])
    assert d["counts"]["K4"] == 2
    for e in d["edits"]:
        assert P1_TEXT[e["char_start"]:e["char_end"]] == e["orig"]
        assert {"o_start", "o_end", "sentence", "type"} <= set(e)


def test_rebuild_edits_from_stored_corrected(annotator):
    from src.diagnosis.kc import rebuild_edits
    fresh = Diagnoser(FakeCorrector(P1_FIXES), annotator, EMAP, RULE).diagnose(P1_TEXT)
    old = {"corrected": fresh["corrected"], "edits": [{"sentence": 0, "orig": "school,", "correction": "school,"}]}
    assert rebuild_edits(P1_TEXT, old, annotator, EMAP, RULE) == fresh["edits"]


def test_rebuild_edits_sentence_mismatch_returns_none(annotator):
    from src.diagnosis.kc import rebuild_edits
    assert rebuild_edits(P1_TEXT, {"corrected": ["only one"]}, annotator, EMAP, RULE) is None
    assert rebuild_edits(P1_TEXT, {}, annotator, EMAP, RULE) is None


def test_adjacent_subword_edits_merged(annotator):
    text = "So everybody is gonna try."
    d = Diagnoser(FakeCorrector({text: "So everybody is going to try."}), annotator, EMAP, RULE).diagnose(text)
    from src.diagnosis.spans import apply_edits
    assert [(e["orig"], e["correction"]) for e in d["edits"]] == [("gonna", "going to")]
    assert apply_edits(text, d["edits"], {0}) == "So everybody is going to try."


def test_merge_only_inside_a_word(annotator):
    text = "The students, that came."
    d = Diagnoser(FakeCorrector({text: "The student that came."}), annotator, EMAP, RULE).diagnose(text)
    assert sorted(e["kc"] for e in d["edits"]) == ["K13", "K2"]          # danh từ số nhiều + bỏ dấu phẩy
