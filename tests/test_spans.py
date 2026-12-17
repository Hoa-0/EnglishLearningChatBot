"""Vị trí ký tự của chỉnh sửa trong văn bản gốc, áp chỉnh sửa, mức tin cậy."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.bank.textbook import split_sentences
from src.diagnosis.spans import (GROUPS, apply_edits, edit_char_span, group_of, severity,
                                 split_sentences_with_offsets, token_char_spans)

MESSY = ("My sister’s friend   don’t like e-mail — really!\n\nShe go to school,\tand she don't like it.  "
         " \"Why?\" he asked. Mr. Smith left at 5 p.m. today 😀 ok.")


@pytest.fixture(scope="module")
def nlp():
    from src.diagnosis.service import _annotator
    return _annotator()


def test_offsets_match_split_sentences():
    got = split_sentences_with_offsets(MESSY)
    assert [s for s, _, _ in got] == split_sentences(MESSY)


def test_offsets_survive_whitespace():
    for sent, start, cmap in split_sentences_with_offsets(MESSY):
        assert cmap[0] == start and len(cmap) == len(sent)
        for i, ch in enumerate(sent):
            if not ch.isspace():
                assert MESSY[cmap[i]] == ch


def test_token_spans_cases(nlp):
    for sent, start, cmap in split_sentences_with_offsets(MESSY):
        doc = nlp.parse(sent, tokenise=True)
        spans = token_char_spans(doc, cmap)
        assert len(spans) == len(doc)
        for tok, (s, e) in zip(doc, spans):
            assert MESSY[s:e] == tok.text
    # don’t: spaCy tách "do" + "n’t", ghép lại đúng chữ gốc
    sent, start, cmap = split_sentences_with_offsets(MESSY)[0]
    doc = nlp.parse(sent, tokenise=True)
    spans = token_char_spans(doc, cmap)
    i = [t.text for t in doc].index("do")
    assert MESSY[spans[i][0]:spans[i + 1][1]] == "don’t"


def test_edit_char_span_insert_and_end():
    spans = [(0, 3), (4, 6), (7, 13)]           # "She go school"
    assert edit_char_span(spans, 1, 2, 13) == (4, 6)          # thay "go"
    assert edit_char_span(spans, 1, 3, 13) == (4, 13)         # thay hai token
    assert edit_char_span(spans, 2, 2, 13) == (7, 7)          # chèn trước "school"
    assert edit_char_span(spans, 3, 3, 13) == (13, 13)        # chèn cuối câu


def _e(text, orig, correction, nth=0, insert_before=None):
    """Chỉnh sửa giả: tìm `orig` (lần thứ nth) trong text; chèn trước chuỗi `insert_before`."""
    if insert_before is not None:
        i = text.index(insert_before) if insert_before else len(text)
        return {"char_start": i, "char_end": i, "correction": correction, "orig": ""}
    i = -1
    for _ in range(nth + 1):
        i = text.index(orig, i + 1)
    return {"char_start": i, "char_end": i + len(orig), "correction": correction, "orig": orig}


def test_apply_edits():
    t = "She go to school and she like it."
    ed = [_e(t, "go", "goes"), _e(t, "", ",", insert_before=" and"), _e(t, "like", "likes")]
    ed[1]["char_start"] = ed[1]["char_end"] = t.index("and")          # vị trí như edit_char_span cho (chèn trước token)
    assert apply_edits(t, ed, set()) == t
    assert apply_edits(t, ed, {0, 1, 2}) == "She goes to school, and she likes it."
    assert apply_edits(t, ed, {2}) == "She go to school and she likes it."
    t2 = "I saw the the cat."
    assert apply_edits(t2, [_e(t2, "the", "", nth=1)], {0}) == "I saw the cat."
    t3 = "cat sat on mat"
    head = {"char_start": 0, "char_end": 0, "correction": "The", "orig": ""}
    tail = {"char_start": len(t3), "char_end": len(t3), "correction": ".", "orig": ""}
    assert apply_edits(t3, [head, tail], {0, 1}) == "The cat sat on mat."
    t4 = "First para he go.\n\nSecond   para."
    assert apply_edits(t4, [_e(t4, "go", "goes")], {0}) == "First para he goes.\n\nSecond   para."
    t5 = "He did it yesterday ."
    assert apply_edits(t5, [_e(t5, " .", ".")], {0}) == "He did it yesterday."


def test_severity_and_groups():
    p = {"K4": 0.78, "K7": 0.56, "K9": 0.5}
    assert severity("K4", p, 0.5) == "error"
    assert severity("K7", p, 0.5) == "error"
    assert severity("K9", p, 0.5) == "error"
    assert severity("K11", p, 0.5) == "suggestion"
    assert severity(None, p, 0.5) == "suggestion"
    assert group_of("phraseology") == "vocabulary" and group_of("syntax") == "sentence"
    assert group_of(None) == "other"
    assert [g["key"] for g in GROUPS] == ["conventions", "grammar", "vocabulary", "sentence", "cohesion"]


def test_apply_hyphen_and_insert_before_attached_punct():
    t = "an all time high."
    hy = {"char_start": t.index("time"), "char_end": t.index("time"), "correction": "-", "orig": ""}
    assert apply_edits(t, [hy], {0}) == "an all-time high."
    t2 = "the carvings."
    ins = {"char_start": t2.index("."), "char_end": t2.index("."), "correction": "better", "orig": ""}
    assert apply_edits(t2, [ins], {0}) == "the carvings better."


def test_apply_clitic_quote_and_newline_delete():
    t = "I do like it."
    nt = {"char_start": t.index("like"), "char_end": t.index("like"), "correction": "n't", "orig": ""}
    assert apply_edits(t, [nt], {0}) == "I don't like it."
    t2 = "He said hello"
    q = {"char_start": t2.index("hello"), "char_end": t2.index("hello"), "correction": '"', "orig": ""}
    assert apply_edits(t2, [q], {0}) == 'He said "hello'
    t3 = "So I go home.\nExtra I sleep."
    d = {"char_start": t3.index("Extra"), "char_end": t3.index("Extra") + 5, "correction": "", "orig": "Extra"}
    assert apply_edits(t3, [d], {0}) == "So I go home.\nI sleep."
