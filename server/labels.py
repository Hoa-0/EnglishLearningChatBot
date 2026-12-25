"""Tên hiển thị dùng chung giữa các endpoint."""
from src.config import load_kcs
from src.ui_labels import kc_level, skill_card

CRIT_VI = {"cohesion": "Liên kết", "syntax": "Cấu trúc câu", "vocabulary": "Từ vựng",
           "phraseology": "Cụm từ", "grammar": "Ngữ pháp", "conventions": "Chính tả, dấu câu"}


def kcs_by_code() -> dict[str, dict]:
    return {k["code"]: k for k in load_kcs()}


def card(code: str, p: float | None, ui: dict) -> dict:
    return skill_card(code, kcs_by_code()[code], p, ui)


def kc_card(code: str, p: float | None, n_correct: int, settings: dict) -> dict:
    """Thẻ KC viết của người học: nấc "Vững" cần đủ câu đúng không gợi ý (kc_level)."""
    lv = kc_level(p, n_correct, settings) if p is not None else None
    return skill_card(code, kcs_by_code()[code], p, settings["ui"], level=lv)
