"""Câu chứa một chỉnh sửa của bài viết: dùng cho sổ lỗi và bài tập từ lỗi cá nhân."""
from src.diagnosis.spans import apply_edits, split_sentences_with_offsets


def sentence_edits(text: str, edits: list[dict], index: int) -> tuple[str, list[dict], int] | None:
    """(câu gốc, các chỉnh sửa của câu với vị trí tính trong câu, vị trí của chỉnh sửa `index` trong danh sách đó);
    None nếu chỉnh sửa không có vị trí ký tự hoặc không khớp câu nào."""
    target = edits[index]
    if "char_start" not in target:
        return None
    sents = split_sentences_with_offsets(text)
    s = target.get("sentence")
    if s is None or not 0 <= s < len(sents):
        return None
    sent, start, cmap = sents[s]
    end = (cmap[-1] + 1) if cmap else start
    raw = text[start:end]
    local, local_i = [], None
    for i, e in enumerate(edits):
        if e.get("sentence") != s or "char_start" not in e or not (start <= e["char_start"] <= e["char_end"] <= end):
            continue
        if i == index:
            local_i = len(local)
        local.append({**e, "char_start": e["char_start"] - start, "char_end": e["char_end"] - start})
    if local_i is None:
        return None
    return raw, local, local_i


def apply_in_sentence(raw: str, local: list[dict], accepted: set[int]) -> str:
    return " ".join(apply_edits(raw, local, accepted).split())
