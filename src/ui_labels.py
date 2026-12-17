"""Số liệu lõi thành lời cho người học (giao diện web). Ngưỡng ở khối `ui` của settings.yaml;
cận dưới thuộc nấc trên (điểm 3.0 -> "Khá", mastery 0.75 -> "Vững")."""
from bisect import bisect_right


def _band(x: float, bands: list[float], labels: list[str]) -> dict:
    i = bisect_right(bands, x)
    return {"label": labels[i], "level": i}


def score_label(score: float, ui: dict) -> dict:
    return _band(score, ui["score_bands"], ui["score_labels"])


def mastery_level(p: float, ui: dict) -> dict:
    return _band(p, ui["mastery_bands"], ui["mastery_labels"])


def mastery_change(before: float, after: float, ui: dict) -> str:
    """So theo NẤC (không theo số): "up" | "down" | "same"."""
    a, b = mastery_level(before, ui)["level"], mastery_level(after, ui)["level"]
    return "up" if b > a else "down" if b < a else "same"


def skill_card(code: str, kc: dict, p: float | None, ui: dict) -> dict:
    """Thẻ kỹ năng: tên dễ hiểu, mô tả, ví dụ sai -> đúng, nấc (p = None: không có nấc)."""
    lv = mastery_level(p, ui) if p is not None else {"level": None, "label": None}
    return {"code": code, "label": kc.get("label_vi") or kc["name"], "description": kc.get("description", ""),
            "example_wrong": kc.get("example_wrong", ""), "example_right": kc.get("example_right", ""),
            "criterion": kc["criterion"], "level": lv["level"], "level_label": lv["label"]}
