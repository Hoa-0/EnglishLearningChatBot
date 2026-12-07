"""Cặp câu (gốc, đã sửa) từ file M2 để huấn luyện mô hình sửa câu (MR1)."""
from src.bank.m2 import UNK, Sentence, apply_edits, detokenize, split_type


def sentence_pair(sent: Sentence) -> tuple[str, str] | None:
    """(câu gốc, câu đã áp mọi chỉnh sửa của người gán 0), dạng văn bản thường. Câu có UNK bị bỏ vì người
    gán không đưa ra bản sửa. Câu không lỗi vẫn giữ (gốc = đích) để mô hình học cách không sửa câu đúng."""
    if any(split_type(e.etype)[1] == UNK for e in sent.edits):
        return None
    return detokenize(sent.tokens), detokenize(apply_edits(sent.tokens, sent.edits))
