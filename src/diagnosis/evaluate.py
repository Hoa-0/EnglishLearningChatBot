"""Chấm mô hình sửa câu theo ERRANT (MR1): F0.5 tổng và precision/recall theo KC.

Chỉnh sửa khớp khi trùng (vị trí bắt đầu, vị trí kết thúc, chuỗi sửa) trên token của câu gốc trong M2 —
cùng cách tính mặc định của errant_compare (span-based correction). mode="detection": chỉ cần trùng vị trí
(errant_compare -ds) — đúng thước đo cho chẩn đoán, vốn chỉ đếm lỗi theo KC chứ không dùng chuỗi sửa. KC của chỉnh sửa gán bằng
src.bank.m2.kc_of_edit, giống hệt kho bài tập.
"""
from collections import defaultdict

from src.bank.m2 import Edit, kc_of_edit

BETA = 0.5


def prf(tp: int, fp: int, fn: int, beta: float = BETA) -> tuple[float, float, float]:
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    b2 = beta * beta
    f = (1 + b2) * p * r / (b2 * p + r) if p + r else 0.0
    return p, r, f


def errant_edits(annotator, tokens: list[str], corrected: str) -> list[Edit]:
    """Chỉnh sửa ERRANT giữa câu gốc (đã tách token như M2) và câu sửa (văn bản thường)."""
    orig = annotator.parse(" ".join(tokens), tokenise=False)
    cor = annotator.parse(corrected, tokenise=True)
    return [Edit(e.o_start, e.o_end, e.type, e.c_str) for e in annotator.annotate(orig, cor)
            if e.type != "noop"]


def _key(e: Edit, mode: str = "correction") -> tuple:
    return (e.start, e.end, e.correction) if mode == "correction" else (e.start, e.end)


def score_corpus(items, errant_map: dict, rule=None, mode: str = "correction") -> dict:
    """items: [(tokens, gold_edits, system_edits)]. Trả về {"overall": {...}, "per_kc": {KC: {...}}}.
    mode: "correction" (vị trí + chuỗi sửa) hoặc "detection" (chỉ vị trí)."""
    if mode not in ("correction", "detection"):
        raise ValueError(f"mode lạ: {mode}")
    total = {"tp": 0, "fp": 0, "fn": 0}
    per = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    for tokens, gold, system in items:
        g = {_key(e, mode): e for e in gold}
        s = {_key(e, mode): e for e in system}
        for key, e in g.items():
            kind = "tp" if key in s else "fn"
            total[kind] += 1
            hit = kc_of_edit(e, tokens, errant_map, rule)
            if hit:
                per[hit[0]][kind] += 1
        for key, e in s.items():
            if key not in g:
                total["fp"] += 1
                hit = kc_of_edit(e, tokens, errant_map, rule)
                if hit:
                    per[hit[0]]["fp"] += 1

    def finish(c):
        p, r, f = prf(c["tp"], c["fp"], c["fn"])
        return {**c, "precision": p, "recall": r, "f05": f}

    return {"overall": finish(total), "per_kc": {k: finish(v) for k, v in sorted(per.items())}}
