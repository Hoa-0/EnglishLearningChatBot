"""Trang phân tích bài viết: số thống kê, điểm mạnh / điểm yếu theo tiêu chí, tóm tắt lỗi. Chỉ là luật và đếm,
không gọi mô hình."""
import re
from collections import Counter

from src.bank.textbook import split_sentences
from src.ui_labels import score_label

_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")


def _words(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text)]


def _mattr(words: list[str], window: int) -> float | None:
    """Moving-average type-token ratio; văn bản ngắn hơn cửa sổ thì là TTR của cả bài."""
    if not words:
        return None
    if len(words) <= window:
        return len(set(words)) / len(words)
    counts = Counter(words[:window])
    total = len(counts)
    for i in range(window, len(words)):
        counts[words[i]] += 1
        old = words[i - window]
        counts[old] -= 1
        if not counts[old]:
            del counts[old]
        total += len(counts)
    return total / (len(words) - window + 1) / window


def essay_stats(text: str, window: int) -> dict:
    words = _words(text)
    sentences = [s for s in split_sentences(text) if _WORD.search(s)]
    return {"words": len(words), "sentences": len(sentences),
            "avg_sentence_len": len(words) / len(sentences) if sentences else 0.0,
            "mattr": _mattr(words, window)}


def strengths_weaknesses(scores: dict, ui: dict, threshold: float, goal_criteria: list[str]) -> dict:
    """Điểm yếu = tiêu chí mục tiêu. Điểm mạnh = tiêu chí ở nấc cao nhất; không có thì tiêu chí cao nhất nếu đạt
    ngưỡng. Hai danh sách không giao nhau."""
    weak = list(goal_criteria)
    top = len(ui["score_labels"]) - 1
    strong = [c for c, v in scores.items() if score_label(v, ui)["level"] == top and c not in weak]
    if not strong:
        rest = [(v, c) for c, v in scores.items() if c not in weak and v >= threshold]
        if rest:
            strong = [max(rest, key=lambda t: t[0])[1]]
    return {"strengths": strong, "weaknesses": weak}


def _kc_key(code: str):
    return (int(code[1:]) if code[1:].isdigit() else 10 ** 6, code)


def error_summary(edits: list[dict], n_words: int) -> dict:
    """Chỉ đếm lỗi (severity "error"), không đếm gợi ý. top_kcs: tối đa 3 kỹ năng nhiều lỗi nhất."""
    errs = [e for e in edits if e.get("severity") == "error"]
    by_group = Counter(e["group"] for e in errs)
    by_kc = Counter(e["kc"] for e in errs if e.get("kc"))
    top = sorted(by_kc.items(), key=lambda t: (-t[1], _kc_key(t[0])))[:3]
    return {"per_100_words": 100 * len(errs) / n_words if n_words else 0.0,
            "by_group": [{"key": k, "n": n} for k, n in by_group.most_common()],
            "top_kcs": [{"kc": k, "n": n} for k, n in top]}
