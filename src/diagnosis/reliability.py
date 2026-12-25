"""KC nào đủ tin để dùng trong chẩn đoán (điều chỉnh mastery, tô "lỗi", sinh bài từ lỗi cá nhân).

Điều kiện (người dùng chốt 2026-12-25): có ít nhất diagnosis.min_support chỉnh sửa dự đoán trên W&I dev VÀ cận dưới
khoảng tin cậy Wilson (z = diagnosis.wilson_z) của precision phát hiện >= diagnosis.min_wilson_lower. Dùng cận dưới
thay cho precision điểm để KC ít dự đoán (khoảng tin cậy rộng) không lọt qua nhờ may mắn.
"""
import math


def wilson_lower(tp: int, n: int, z: float) -> float:
    if n <= 0 or tp <= 0:
        return 0.0
    p = tp / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, centre - half)


def reliable_precision(per_kc: dict[str, dict], cfg: dict) -> dict[str, float]:
    """{KC: precision} chỉ cho KC đạt điều kiện; per_kc: {KC: {"tp", "fp", ...}} như eval_gec ghi ra."""
    d = cfg["diagnosis"]
    out = {}
    for k, c in per_kc.items():
        n = c["tp"] + c["fp"]
        if n >= max(1, int(d["min_support"])) and wilson_lower(c["tp"], n, float(d["wilson_z"])) >= d["min_wilson_lower"]:
            out[k] = c["tp"] / n
    return out
