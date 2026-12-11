"""Chẩn đoán lỗi theo KC trên một bài viết và điều chỉnh mastery (MR1).

    d = Diagnoser(corrector, annotator, errant_map, rule).diagnose(text)
    m = adjust_mastery(init_mastery(scores), error_rates(d["counts"], d["n_words"]), precision, cfg)
`corrector`: hàm nhận danh sách câu, trả về danh sách câu đã sửa — Qwen + LoRA chạy trên Colab (gọi qua
HTTP) hoặc mô hình nhỏ chạy trên máy; phần chẩn đoán không phụ thuộc mô hình cụ thể.
"""
from collections import Counter
from typing import Callable

from src.bank.m2 import Edit, kc_of_edit
from src.diagnosis.spans import edit_char_span, split_sentences_with_offsets, token_char_spans

Corrector = Callable[[list[str]], list[str]]


class Diagnoser:
    def __init__(self, corrector: Corrector, annotator, errant_map: dict, rule=None):
        self.corrector, self.annotator = corrector, annotator
        self.errant_map, self.rule = errant_map, rule

    def diagnose(self, text: str) -> dict:
        sents = split_sentences_with_offsets(text)
        fixed = self.corrector([s for s, _, _ in sents])
        found = sentence_edits(text, sents, fixed, self.annotator, self.errant_map, self.rule)
        counts = Counter(e["kc"] for e in found if e["kc"])
        return {"n_words": len(text.split()), "n_sentences": len(sents), "counts": counts,
                "edits": found, "corrected": fixed}


def sentence_edits(text: str, sents: list[tuple[str, int, list[int]]], fixed: list[str], annotator,
                   errant_map: dict, rule=None) -> list[dict]:
    """Chỉnh sửa ERRANT của từng câu, kèm KC và vị trí ký tự trong văn bản gốc.
    Câu gốc tách token bằng spaCy (không tách theo khoảng trắng: dấu câu dính chữ sinh chỉnh sửa giả và làm
    gán sai loại lỗi, ví dụ don't → doesn't thành R:OTHER thay vì VERB:SVA). Bỏ chỉnh sửa không đổi gì."""
    found = []
    for i, ((src, _, cmap), cor) in enumerate(zip(sents, fixed)):
        doc = annotator.parse(src, tokenise=True)
        tokens = [t.text for t in doc]
        spans = token_char_spans(doc, cmap)
        sent_end = spans[-1][1] if spans else cmap[-1] + 1
        orig_doc = annotator.parse(" ".join(tokens), tokenise=False)     # như errant_edits (đánh giá MR1)
        cor_doc = annotator.parse(cor, tokenise=True)
        for a in annotator.annotate(orig_doc, cor_doc):
            if a.type == "noop":
                continue
            e = Edit(a.o_start, a.o_end, a.type, a.c_str)
            cs, ce = edit_char_span(spans, e.start, e.end, sent_end)
            orig = text[cs:ce]
            # chuỗi sửa lấy nguyên văn từ câu đã sửa (giữ khoảng trắng gốc: "all-time", "going to")
            correction = (cor[cor_doc[a.c_start].idx:cor_doc[a.c_end - 1].idx + len(cor_doc[a.c_end - 1].text)]
                          if a.c_end > a.c_start else "")
            if " ".join(orig.split()) == correction:
                continue
            hit = kc_of_edit(e, tokens, errant_map, rule)
            item = {"sentence": i, "type": e.etype, "orig": orig, "correction": correction,
                    "kc": hit[0] if hit else None, "o_start": e.start, "o_end": e.end,
                    "char_start": cs, "char_end": ce, "_c": (a.c_start, a.c_end)}
            prev = found[-1] if found and found[-1]["sentence"] == i else None
            inside_word = 0 < cs < len(text) and text[cs - 1].isalnum() and text[cs].isalnum()
            if prev and cs == prev["char_end"] and cs > prev["char_start"] and ce > cs and inside_word:
                # hai chỉnh sửa sát nhau trong cùng một chữ (spaCy tách "gonna" = gon + na): gộp thành một,
                # chuỗi sửa lấy nguyên văn đoạn tương ứng trong câu đã sửa
                c0, c1 = prev["_c"][0], a.c_end
                prev.update(orig=text[prev["char_start"]:ce], char_end=ce, o_end=e.end, _c=(c0, c1),
                            correction=(cor[cor_doc[c0].idx:cor_doc[c1 - 1].idx + len(cor_doc[c1 - 1].text)]
                                        if c1 > c0 else ""), kc=prev["kc"] or item["kc"])
                continue
            found.append(item)
    for f in found:
        f.pop("_c", None)
    return found


def rebuild_edits(text: str, diag: dict, annotator, errant_map: dict, rule=None) -> list[dict] | None:
    """Dựng lại chỉnh sửa (có vị trí ký tự) từ các câu Qwen đã sửa lưu trong diag["corrected"] — cho bài chẩn
    đoán bằng phiên bản cũ, không cần máy phục vụ. None nếu không có hoặc số câu không khớp với cách tách câu hiện tại."""
    fixed = diag.get("corrected")
    sents = split_sentences_with_offsets(text)
    if not fixed or len(fixed) != len(sents):
        return None
    return sentence_edits(text, sents, fixed, annotator, errant_map, rule)


def error_rates(counts: dict[str, int], n_words: int) -> dict[str, float]:
    """Số lỗi mỗi KC trên 100 từ."""
    return {k: c * 100 / n_words for k, c in counts.items()} if n_words else {}


def adjust_mastery(m0: dict[str, float], rates: dict[str, float], precision: dict[str, float],
                   cfg: dict) -> dict[str, float]:
    """m_k = m_k − α × (lỗi KC k trên 100 từ) / 10, kẹp [init_min, init_max]; chỉ cho KC có precision
    chẩn đoán >= diagnosis.min_precision (đo trên W&I dev). KC khác giữ khởi tạo từ DeBERTa."""
    d, lo, hi = cfg["diagnosis"], cfg["mastery"]["init_min"], cfg["mastery"]["init_max"]
    out = dict(m0)
    for k, rate in rates.items():
        if rate > 0 and precision.get(k, 0.0) >= d["min_precision"]:
            out[k] = min(hi, max(lo, m0[k] - d["alpha"] * rate / 10))
    return out
