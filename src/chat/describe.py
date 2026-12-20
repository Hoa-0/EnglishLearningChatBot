"""MR7 bước 1: mô tả chỉnh sửa bằng một câu tiếng Việt cố định dựng từ nhãn ERRANT (không do mô hình sinh).

Đánh giá MR6/P2 cho thấy Qwen hay nhận sai loại lỗi (câu dính dấu phẩy → "dấu nháy", critic → "động từ", chèn
"out" → "thay in bằng out"). Câu mô tả nêu sẵn thao tác (thiếu / thừa / thay), từ loại và chỗ sửa để mô hình không
phải tự đoán.
"""
OP_VI = {"M": "thiếu", "U": "thừa", "R": "dùng sai"}

# Nhãn con cụ thể hơn từ loại (ERRANT: VERB:TENSE, NOUN:NUM, ...)
SUB_VI = {
    "VERB:TENSE": "thì của động từ",
    "VERB:SVA": "hòa hợp chủ ngữ – động từ (số ít/số nhiều của động từ)",
    "VERB:FORM": "dạng của động từ (to + V, V-ing, V nguyên mẫu, quá khứ phân từ)",
    "VERB:INFL": "cách chia (biến tố) của động từ",
    "NOUN:NUM": "số ít / số nhiều của danh từ",
    "NOUN:POSS": "sở hữu cách ('s / s')",
    "NOUN:INFL": "dạng số nhiều bất quy tắc của danh từ",
    "ADJ:FORM": "dạng so sánh của tính từ",
}
POS_VI = {
    "NOUN": "danh từ", "VERB": "động từ", "ADJ": "tính từ", "ADV": "trạng từ", "PREP": "giới từ",
    "DET": "mạo từ / từ hạn định", "PRON": "đại từ", "CONJ": "liên từ", "PART": "tiểu từ của cụm động từ",
    "PUNCT": "dấu câu", "SPELL": "chính tả (viết sai chữ)", "ORTH": "viết hoa hoặc khoảng trắng",
    "WO": "trật tự từ", "MORPH": "dạng từ (cùng gốc, khác từ loại)", "CONTR": "dạng rút gọn (dấu nháy)",
}
# Loại không có thao tác thiếu/thừa có nghĩa riêng: luôn là "thay"
_REPLACE_ONLY = {"SPELL", "ORTH", "WO", "MORPH"}


def _q(s: str) -> str:
    return f"'{s}'" if s else "∅"


def describe_edit(etype: str | None, orig: str, correction: str) -> str:
    """Một câu mô tả chỉnh sửa. etype None (bài giáo trình): chỉ suy thao tác từ chỗ rỗng."""
    orig, correction = (orig or "").strip(), (correction or "").strip()
    op, _, label = (etype or "").partition(":")
    if op not in OP_VI:
        op = "M" if not orig else "U" if not correction else "R"
        label = ""
    what = (SUB_VI.get(label) or POS_VI.get(label.split(":")[0])) if label else None
    kind = what + " " if what else "từ "
    if op == "M" and label not in _REPLACE_ONLY:          # bài tập so theo từ: phía kia có thể không rỗng
        act = f"thiếu {kind}— " + (f"cần thêm {_q(correction)}" if not orig else f"sửa {_q(orig)} thành {_q(correction)}")
    elif op == "U" and label not in _REPLACE_ONLY:
        act = f"thừa {kind}— " + (f"cần bỏ {_q(orig)}" if not correction else f"sửa {_q(orig)} thành {_q(correction)}")
    else:
        act = f"lỗi {what}" if what else "dùng sai từ"
        act += f" — thay {_q(orig)} bằng {_q(correction)}"
    return f"Loại lỗi (phân tích tự động): {act}."


def describe_changes(etype: str | None, changes: list[tuple[str, str]]) -> str | None:
    """Mô tả cho bài tập: `changes` là các cặp (cụm sai, cụm đúng) giữa câu sai và đáp án."""
    if not changes:
        return None
    if len(changes) == 1:
        return describe_edit(etype, *changes[0])
    return describe_edit(etype, " … ".join(a for a, _ in changes), " … ".join(b for _, b in changes))
