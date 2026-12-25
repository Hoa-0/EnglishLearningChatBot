"""Câu hỏi thêm về MỘT lỗi đang bàn: nhận dạng theo luật (config/chat_intents.yaml, khóa `followup_kinds`) và câu trả
lời dựng từ nội dung đã kiểm — gợi ý, nguyên nhân, quy tắc của KC (config/kc.yaml), các ý của thẻ ngữ pháp đã kiểm,
cặp ví dụ đã kiểm. Mô hình không trả lời các dạng này; tutor.py chỉ cho Qwen diễn đạt lại phần văn xuôi, ví dụ luôn giữ
nguyên văn.

    kind = followup_kind(question, rules)            # tip | practice | severity | alternative | scope | None
    prose, pairs = verified_answer(kind or "why", target, objects)
"""
from functools import lru_cache

from src.chat.context import CRIT_VI, kc_info
from src.chat.intent import _has, _norm

KINDS = ("practice", "tip", "severity", "alternative", "scope")


def followup_kind(question: str, rules: dict) -> str | None:
    t = _norm(question)
    kinds = rules.get("followup_kinds") or {}
    return next((k for k in KINDS if _has(t, kinds.get(k, []))), None)


@lru_cache(maxsize=1)
def _card_points() -> dict[str, list[str]]:
    from src.kb.grammar import load_cards_from_config
    return {c["kc"]: c["points"] for c in load_cards_from_config() if c["reviewed"]}


def _q(s: str) -> str:
    return f"“{s}”"


def _change(ctx: dict) -> str:
    a, b = ctx.get("orig") or "", ctx.get("correction") or ""
    if not a:
        return f"thêm {_q(b)}"
    if not b:
        return f"bỏ {_q(a)}"
    return f"{_q(a)} → {_q(b)}"


def _pairs(k: dict) -> list[tuple[str, str]]:
    out = [(k["example_wrong"], k["example_right"])]
    ex = k.get("explain_example")
    if ex:
        out.append((ex["wrong"], ex["right"]))
    return out


def verified_answer(kind: str, target, objects: list) -> tuple[str, list[tuple[str, str]]]:
    """(văn xuôi, cặp ví dụ) cho `kind` (một trong KINDS hoặc "why"). target.kc phải có trong kc.yaml."""
    k = kc_info()[target.kc]
    label, ctx = k.get("label_vi") or k["name"], target.ctx
    where = f"Chỗ sửa {_change(ctx)}" if target.kind == "edit" else "Bài này"
    if kind == "tip":
        return (f"Mẹo nhận ra lỗi {label.lower()}: {k['hint']}\nLỗi này hay gặp vì: {k['cause_vi']}", _pairs(k))
    if kind == "practice":
        return (f"Để bớt sai lỗi {label.lower()}, bạn luyện thêm các câu cùng kỹ năng này (nút Luyện thêm, hoặc xin "
                f"mình bài tương tự). Khi làm, chú ý: {k['hint']}", _pairs(k)[:1])
    if kind == "severity":
        same = sum(1 for o in objects if o.kind == "edit" and o.kc == target.kc)
        n = f" Trong bài này có {same} chỗ thuộc kỹ năng này." if target.kind == "edit" and same else ""
        return (f"{where} thuộc kỹ năng {label} (nhóm {CRIT_VI.get(k['criterion'], k['criterion'])}); lỗi loại "
                f"này ảnh hưởng tới điểm {CRIT_VI.get(k['criterion'], k['criterion']).lower()} của bài viết.{n}", [])
    if kind == "alternative":
        after = f" (câu sau khi sửa: {_q(ctx['corrected_sentence'])})" if ctx.get("corrected_sentence") else ""
        return (f"Hệ thống chỉ đề xuất một cách sửa: {_change(ctx)}{after}. Bạn có thể viết khác, miễn là theo "
                f"đúng quy tắc: {k['rule']}", _pairs(k)[:1])
    if kind == "scope":
        pts = _card_points().get(target.kc, [])
        extra = "\n" + "\n".join(f"- {p}" for p in pts) if pts else ""
        return (f"Quy tắc {label.lower()}: {k['rule']}{extra}", _pairs(k))
    return (f"{where}. Quy tắc — {label}: {k['rule']}\nNguyên nhân thường gặp: {k['cause_vi']}", _pairs(k)[:1])


def render(prose: str, pairs: list[tuple[str, str]]) -> str:
    if not pairs:
        return prose
    return prose + "\n\nVí dụ:\n" + "\n".join(f"- ✗ {w} → ✓ {r}" for w, r in pairs)
