"""Cắt bài đọc dài: giữ trọn đoạn đầu cho đến giới hạn số từ; đoạn đầu đã quá dài thì cắt ở cuối câu."""
import re



def _words(s: str) -> int:
    return len(s.split())


def trim_passage(text: str, max_words: int) -> str:
    if _words(text) <= max_words:
        return text
    paras = [p for p in text.split("\n")]
    kept, n = [], 0
    for p in paras:
        if n + _words(p) > max_words:
            break
        kept.append(p)
        n += _words(p)
    if any(x.strip() for x in kept):
        return "\n".join(kept).rstrip()
    out = ""
    for m in re.finditer(r"[^.!?]*[.!?][\"”’']?", paras[0]):
        cand = paras[0][: m.end()]
        if _words(cand) > max_words:
            break
        out = cand
    return out.strip() or " ".join(paras[0].split()[:max_words])
