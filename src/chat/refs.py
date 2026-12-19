"""Đối tượng đang hiện trên màn hình và giải tham chiếu bằng luật ("lỗi thứ hai", "lỗi cuối", "câu đó", "nó").

Không dùng mô hình: số thứ tự lỗi khớp đúng số người học thấy trên trang (thứ tự `corrections.edits`, 1-based).
Tiêu điểm (`focus`) là số của đối tượng được nhắc gần nhất, hoặc lỗi người học vừa bấm "Hỏi thêm trợ lý".
"""
import re
from dataclasses import dataclass, field

from src.chat.context import edit_context
from src.kb.search import strip_accents


@dataclass
class ChatObject:
    n: int | None              # số thứ tự trên màn hình (None: bài luyện đang xem)
    kind: str                  # "edit" | "exercise"
    kc: str | None
    label: str                 # mô tả ngắn, ví dụ "go → goes"
    ctx: dict = field(default_factory=dict)   # ngữ cảnh dựng sẵn cho trợ lý (essay_edit_context / exercise_context)


@dataclass
class Resolution:
    target: ChatObject | None
    requested: int | None      # số người học hỏi (kể cả khi ngoài khoảng)
    out_of_range: bool
    mentioned: bool            # câu hỏi có nhắc tới một đối tượng (dù giải được hay không)


def _change(orig: str, corr: str) -> str:
    if not orig:
        return f"thêm “{corr}”"
    if not corr:
        return f"bỏ “{orig}”"
    return f"{orig} → {corr}"


def edit_objects(text: str, edits: list[dict], kcs: dict) -> list[ChatObject]:
    """Chỉnh sửa theo thứ tự hiển thị → đối tượng đánh số 1…n, kèm ngữ cảnh giải thích từng lỗi."""
    return [ChatObject(n=i, kind="edit", kc=e.get("kc"), label=_change(e["orig"], e["correction"]),
                       ctx=edit_context(text, e, kcs)) for i, e in enumerate(edits, 1)]


NUM_WORDS = {"nhat": 1, "mot": 1, "hai": 2, "ba": 3, "bon": 4, "tu": 4, "nam": 5, "sau": 6, "bay": 7, "tam": 8,
             "chin": 9, "muoi": 10}
NO_PREFIX = {"hai", "ba", "bon", "bay", "tam", "chin", "muoi"}   # không có "thứ/số": "lỗi sau" là lỗi tiếp theo
NOUN = r"(?:loi|cau)"          # "chỗ" được đổi thành "lỗi" trên văn bản CÓ dấu trước khi bỏ dấu: "cho" (= give) không phải tham chiếu
_NUM = re.compile(rf"\b{NOUN}\s+(?:(thu|so)\s+)?(\d+|{'|'.join(NUM_WORDS)})\b")
_FIRST = re.compile(rf"\b{NOUN}\s+(?:dau tien|dau)\b")
_LAST = re.compile(rf"\b{NOUN}\s+cuoi(?:\s+cung)?\b")
_NEXT = re.compile(rf"\b{NOUN}\s+(?:tiep theo|ke tiep|tiep|sau)\b")
_DEIXIS = re.compile(r"\b(?:loi|cau|cai|bai)\s+(?:do|nay|ay|kia|tren)\b")
_IT = re.compile(r"(?<!\w)nó(?!\w)")


def _number(q: str) -> int | None:
    for m in _NUM.finditer(q):
        prefix, tok = m.group(1), m.group(2)
        if tok.isdigit():
            return int(tok)
        if prefix or tok in NO_PREFIX:
            return NUM_WORDS[tok]
    return None


def resolve(question: str, objects: list[ChatObject], focus: int | None) -> Resolution:
    raw = (question or "").lower()
    q = strip_accents(raw.replace("chỗ", "lỗi"))
    numbered = [o for o in objects if o.n is not None]
    by_n = {o.n: o for o in numbered}

    def pick(n: int) -> Resolution:
        o = by_n.get(n)
        return Resolution(o, n, o is None, True)

    n = _number(q)
    if n is not None:
        return pick(n)
    if _FIRST.search(q):
        return pick(1)
    if _LAST.search(q):
        return pick(max(by_n)) if by_n else Resolution(None, None, True, True)
    if _NEXT.search(q):
        return pick((focus or 0) + 1)
    if _DEIXIS.search(q) or _IT.search(raw):
        if focus is not None and focus in by_n:
            return Resolution(by_n[focus], focus, False, True)
        loose = [o for o in objects if o.n is None]
        if len(loose) == 1:                        # mạch bài luyện: "câu này" là bài đang xem
            return Resolution(loose[0], None, False, True)
        return Resolution(None, None, False, True)
    return Resolution(None, None, False, False)
