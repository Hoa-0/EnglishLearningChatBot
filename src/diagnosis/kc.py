"""Chẩn đoán lỗi theo KC trên một bài viết và điều chỉnh mastery (MR1).

    d = Diagnoser(corrector, annotator, errant_map, rule).diagnose(text)
    m = adjust_mastery(init_mastery(scores), error_rates(d["counts"], d["n_words"]), precision, cfg)
`corrector`: hàm nhận danh sách câu, trả về danh sách câu đã sửa — Qwen + LoRA chạy trên Colab (gọi qua
HTTP) hoặc mô hình nhỏ chạy trên máy; phần chẩn đoán không phụ thuộc mô hình cụ thể.
"""
from collections import Counter
from typing import Callable

from src.bank.textbook import split_sentences
from src.diagnosis.evaluate import errant_edits
from src.bank.m2 import kc_of_edit

Corrector = Callable[[list[str]], list[str]]


class Diagnoser:
    def __init__(self, corrector: Corrector, annotator, errant_map: dict, rule=None):
        self.corrector, self.annotator = corrector, annotator
        self.errant_map, self.rule = errant_map, rule

    def diagnose(self, text: str) -> dict:
        sents = split_sentences(text)
        fixed = self.corrector(sents)
        counts, found = Counter(), []
        for i, (src, cor) in enumerate(zip(sents, fixed)):
            tokens = [t.text for t in self.annotator.parse(src)]
            for e in errant_edits(self.annotator, tokens, cor):
                hit = kc_of_edit(e, tokens, self.errant_map, self.rule)
                if hit:
                    counts[hit[0]] += 1
                found.append({"sentence": i, "type": e.etype, "orig": " ".join(tokens[e.start:e.end]),
                              "correction": e.correction, "kc": hit[0] if hit else None})
        return {"n_words": len(text.split()), "n_sentences": len(sents), "counts": counts,
                "edits": found, "corrected": fixed}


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
