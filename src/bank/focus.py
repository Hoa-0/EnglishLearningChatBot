"""Bài "phần in đậm": đề là cả câu, chỗ cần xét đánh dấu **…**; đáp án chỉ là phần đó.

Dùng cho bài sinh từ lỗi cá nhân (P5): câu của người học có thể còn lỗi mà bộ sửa không phát hiện, nên bài chỉ hỏi
đúng chỗ của lỗi đích (người học sửa luôn chỗ khác cũng không bị chấm sai). Dạng bài vẫn là `choose` / `fix` và
cách chấm không đổi (so đáp án với phần in đậm đã sửa); chỉ đề và cách hiện khác.
"""
import re

MARK = "**"
_FOCUS = re.compile(r"\*\*(.+?)\*\*", re.S)


def split_focus(prompt: str | None) -> tuple[str, str, str] | None:
    """(trước, phần in đậm, sau) nếu đề có đúng một chỗ **…**; ngược lại None."""
    if not prompt:
        return None
    found = list(_FOCUS.finditer(prompt))
    if len(found) != 1:
        return None
    m = found[0]
    return prompt[:m.start()], m.group(1), prompt[m.end():]


def has_focus(ex: dict) -> bool:
    return ex.get("type") in ("choose", "fix") and split_focus(ex.get("prompt")) is not None


def plain(prompt: str) -> str:
    """Đề bỏ dấu in đậm (câu sai đầy đủ)."""
    parts = split_focus(prompt)
    return prompt if parts is None else parts[0] + parts[1] + parts[2]


def fill(prompt: str, span: str) -> str:
    """Câu đầy đủ khi thay phần in đậm bằng `span` (vd. đáp án, hoặc câu trả lời của người học)."""
    parts = split_focus(prompt)
    if parts is None:
        return span
    before, _, after = parts
    return before + span + after


def mark_change(wrong: str, correct: str) -> tuple[str, str, str] | None:
    """Đề có phần in đậm và hai phần (sai, đúng) từ hai câu chỉ khác nhau ở một chỗ, theo từ (tách bằng khoảng
    trắng). Chỗ thêm/bớt cả từ (một phía rỗng) mở rộng thêm một từ bên cạnh để luôn có chữ để in đậm: ưu tiên từ
    đứng SAU (mạo từ, "to", trợ động từ… gắn với từ sau: "**environment**" → "the environment"), cuối câu thì lấy từ
    đứng trước. None nếu hai câu giống nhau."""
    a, b = wrong.split(), correct.split()
    if a == b:
        return None
    p = 0
    while p < min(len(a), len(b)) and a[p] == b[p]:
        p += 1
    s = 0
    while s < min(len(a), len(b)) - p and a[-1 - s] == b[-1 - s]:
        s += 1
    lo, hi_a, hi_b = p, len(a) - s, len(b) - s
    if lo == hi_a or lo == hi_b:                      # một phía rỗng: thêm từ bên cạnh
        if hi_a < len(a):
            hi_a, hi_b = hi_a + 1, hi_b + 1
        else:
            lo -= 1
    span_w, span_c = " ".join(a[lo:hi_a]), " ".join(b[lo:hi_b])
    prompt = " ".join([*a[:lo], f"{MARK}{span_w}{MARK}", *a[hi_a:]])
    return prompt, span_w, span_c
