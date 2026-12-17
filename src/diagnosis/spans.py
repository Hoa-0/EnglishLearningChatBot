"""Sửa lỗi bài viết: vị trí ký tự của chỉnh sửa trong VĂN BẢN GỐC, áp chỉnh sửa, mức tin cậy.

Bộ tách câu (`split_sentences`) gộp mọi khoảng trắng thành một dấu cách, còn giao diện tô lỗi trên văn bản người
học gõ (giữ xuống dòng, khoảng trắng đôi, dấu nháy cong). Vì vậy mỗi câu đi kèm `char_map`: ký tự thứ i của câu
(bản đã gộp) nằm ở vị trí `char_map[i]` trong văn bản gốc. Token spaCy có `idx` trong câu → đổi sang văn bản gốc.
"""
from src.bank.textbook import _ABBREV, _END

PUNCT_ATTACH = set(",.;:!?)]}%'’\"")       # chèn các dấu này thì dính vào chữ phía trước
JOINERS = {"-", "–", "/"}                  # chèn các dấu này thì dính cả hai phía (all time → all-time)
CLITICS = {c.replace("'", q) for c in ("n't", "'s", "'re", "'ll", "'ve", "'d", "'m") for q in ("'", "’")}
OPEN_QUOTES = {'"', "“", "‘"}

GROUPS = [
    {"key": "conventions", "label": "Chính tả và dấu câu", "criteria": ["conventions"]},
    {"key": "grammar", "label": "Ngữ pháp", "criteria": ["grammar"]},
    {"key": "vocabulary", "label": "Từ vựng", "criteria": ["vocabulary", "phraseology"]},
    {"key": "sentence", "label": "Câu", "criteria": ["syntax"]},
    {"key": "cohesion", "label": "Liên kết", "criteria": ["cohesion"]},
]
OTHER_GROUP = {"key": "other", "label": "Chỉnh sửa khác", "criteria": []}
_GROUP_OF = {c: g["key"] for g in GROUPS for c in g["criteria"]}


def group_of(criterion: str | None) -> str:
    return _GROUP_OF.get(criterion, "other") if criterion else "other"


def severity(kc: str | None, precision: dict[str, float], min_precision: float) -> str:
    """"error" khi KC có precision phát hiện (W&I dev) ≥ ngưỡng; còn lại là "suggestion" (mô hình chưa đủ chắc)."""
    p = precision.get(kc) if kc else None
    return "error" if p is not None and p >= min_precision else "suggestion"


def _normalize(text: str) -> tuple[str, list[int]]:
    """Như " ".join(text.split()) nhưng giữ vị trí gốc của từng ký tự."""
    chars, pos, prev_end, i, n = [], [], None, 0, len(text)
    while i < n:
        if text[i].isspace():
            i += 1
            continue
        j = i
        while j < n and not text[j].isspace():
            j += 1
        if prev_end is not None:                    # một dấu cách thay cho cả cụm khoảng trắng
            chars.append(" ")
            pos.append(prev_end)
        chars.extend(text[i:j])
        pos.extend(range(i, j))
        prev_end, i = j, j
    return "".join(chars), pos


def split_sentences_with_offsets(text: str) -> list[tuple[str, int, list[int]]]:
    """(câu, vị trí đầu câu trong văn bản gốc, char_map) — cùng danh sách câu như split_sentences(text)."""
    norm, pos = _normalize(text)
    out, start = [], 0

    def emit(a: int, b: int):
        seg = norm[a:b]
        lead = len(seg) - len(seg.lstrip())
        sent = seg.strip()
        if sent:
            s0 = a + lead
            out.append((sent, pos[s0], pos[s0:s0 + len(sent)]))

    for m in _END.finditer(norm):
        before = norm[start:m.start() + 1].rstrip(".").split()
        last = before[-1].lower().rstrip(".") if before else ""
        if norm[m.start()] == "." and last in _ABBREV:
            continue
        emit(start, m.end())
        start = m.end()
    emit(start, len(norm))
    return out


def token_char_spans(doc, char_map: list[int]) -> list[tuple[int, int]]:
    """(start, end) trong văn bản gốc cho từng token spaCy của câu (câu đã gộp khoảng trắng)."""
    return [(char_map[t.idx], char_map[t.idx + len(t.text) - 1] + 1) for t in doc]


def edit_char_span(token_spans: list[tuple[int, int]], o_start: int, o_end: int, sent_end: int) -> tuple[int, int]:
    """Chỉ số token ERRANT [o_start, o_end) → đoạn ký tự gốc. Chèn: đoạn rỗng trước token o_start (cuối câu nếu hết)."""
    if o_start == o_end:
        at = token_spans[o_start][0] if o_start < len(token_spans) else sent_end
        return at, at
    return token_spans[o_start][0], token_spans[o_end - 1][1]


def apply_edits(text: str, edits: list[dict], accepted: set[int]) -> str:
    """Áp các chỉnh sửa có chỉ số trong `accepted` (từ cuối lên đầu); mọi ký tự khác giữ nguyên."""
    order = sorted((i for i in accepted if 0 <= i < len(edits)),
                   key=lambda i: (edits[i]["char_start"], edits[i]["char_end"]), reverse=True)
    for i in order:
        cs, ce, cor = edits[i]["char_start"], edits[i]["char_end"], edits[i]["correction"] or ""
        if cs == ce:                                            # chèn
            if not cor:
                continue
            if cor in OPEN_QUOTES and cs < len(text) and text[cs].isalnum():
                text = text[:cs] + cor + text[cs:]             # ngoặc mở: dính chữ phía sau
            elif cor in JOINERS:                                # gạch nối: bỏ khoảng trắng hai bên
                p = cs
                while p > 0 and text[p - 1].isspace():
                    p -= 1
                text = text[:p] + cor + text[cs:]
            elif cor in CLITICS or cor[0] in PUNCT_ATTACH:      # n't/'s, dấu câu: dính chữ trước, giữ cách sau
                p = cs
                while p > 0 and text[p - 1].isspace():
                    p -= 1
                text = text[:p] + cor + text[p:]
            elif cs >= len(text) or text[cs].isspace():         # cuối đoạn/câu: thêm cách phía trước
                sep = " " if cs > 0 and not text[cs - 1].isspace() else ""
                text = text[:cs] + sep + cor + text[cs:]
            elif text[cs] in PUNCT_ATTACH and cs > 0 and not text[cs - 1].isspace():
                text = text[:cs] + " " + cor + text[cs:]       # trước dấu câu dính chữ: "carvings." → "carvings better."
            else:                                               # trước một từ: thêm cách phía sau
                text = text[:cs] + cor + " " + text[cs:]
        elif not cor:                                           # xóa: bỏ luôn một khoảng trắng thừa
            text = text[:cs] + text[ce:]
            if cs > 0 and text[cs - 1] == " " and (cs >= len(text) or text[cs] == " " or text[cs] in PUNCT_ATTACH):
                text = text[:cs - 1] + text[cs:]
            elif (cs == 0 or text[cs - 1] == "\n") and cs < len(text) and text[cs] == " ":
                text = text[:cs] + text[cs + 1:]                # xóa chữ đầu dòng: không để cách thừa
        else:
            text = text[:cs] + cor + text[ce:]
    return text
