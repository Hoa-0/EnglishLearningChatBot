"""Khởi tạo mức thành thạo mọi KC (14 sau MR3) từ 6 điểm DeBERTa.

m_k = (s_c - 1) / 4, kẹp vào [init_min, init_max]; mọi KC thuộc tiêu chí c nhận cùng giá trị.
Tách khỏi phần nạp mô hình để dùng được mà không cần torch.
"""
from src.config import load_kcs, load_settings


def init_mastery(scores: dict[str, float],
                 kcs: list[dict] | None = None,
                 settings: dict | None = None) -> dict[str, float]:
    kcs = kcs if kcs is not None else load_kcs()
    cfg = (settings if settings is not None else load_settings())["mastery"]
    lo, hi = cfg["init_min"], cfg["init_max"]

    missing = sorted({k["criterion"] for k in kcs} - set(scores))
    if missing:
        raise ValueError(f"Thiếu điểm cho tiêu chí: {missing}")

    return {k["code"]: min(hi, max(lo, (scores[k["criterion"]] - 1) / 4)) for k in kcs}
