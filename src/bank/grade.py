"""Chấm một câu trả lời: grade(exercise, answer) -> bool.

Dạng bài (cột `type` của bảng exercise):
    choose, mcq4  chọn một phương án; trả lời bằng chữ hoặc chỉ số phương án; PHÂN BIỆT hoa thường (người học bấm
                  chọn chứ không gõ; 1.849 bài K2 có hai phương án chỉ khác chữ hoa — không phân biệt thì chọn gì cũng đúng)
    fill          điền; `answer` là một chuỗi hoặc danh sách đáp án chấp nhận; không phân biệt hoa thường
    fix           gõ lại câu đã sửa; PHÂN BIỆT hoa thường (lỗi viết hoa là một phần của K2)
    order         sắp xếp; `answer` là danh sách câu đúng thứ tự; trả lời bằng danh sách câu hoặc chỉ số phương án
Mọi dạng đều chuẩn hóa khoảng trắng, dấu nháy cong, khoảng cách quanh dấu câu và gạch nối.
"""
from src.bank.m2 import detokenize

_QUOTES = str.maketrans({"’": "'", "‘": "'", "´": "'", "`": "'", "“": '"', "”": '"', "–": "-", "—": "-"})


def normalize(text: str) -> str:
    return detokenize(str(text).translate(_QUOTES).split())


def _same(a, b, case: bool) -> bool:
    x, y = normalize(a), normalize(b)
    return x == y if case else x.casefold() == y.casefold()


def _pick(options: list | None, answer):
    """Chỉ số phương án -> chữ của phương án; chữ giữ nguyên; chỉ số sai -> None."""
    if isinstance(answer, int) and not isinstance(answer, bool):
        return options[answer] if options and 0 <= answer < len(options) else None
    return answer


def grade(exercise: dict, answer) -> bool:
    kind, key = exercise["type"], exercise["answer"]
    options = exercise.get("options")
    if kind not in ("choose", "mcq4", "fill", "fix", "order"):
        raise ValueError(f"Dạng bài không hỗ trợ: {kind}")
    if answer is None or (isinstance(answer, str) and not answer.strip()):
        return False

    if kind == "order":
        if not isinstance(answer, (list, tuple)) or len(answer) != len(key):
            return False
        picked = [_pick(options, a) for a in answer]
        return all(p is not None and _same(p, k, case=True) for p, k in zip(picked, key))

    picked = _pick(options, answer)
    if picked is None:
        return False
    if kind == "fill":
        accepted = key if isinstance(key, list) else [key]
        return any(_same(picked, k, case=False) for k in accepted)
    return _same(picked, key, case=True)                       # choose, mcq4, fix


def single_correct_option(exercise: dict) -> bool:
    """Bài chọn phương án (choose, mcq4) có đúng MỘT phương án được chấm đúng không. Dạng khác: luôn True.
    Bài có 0 hoặc ≥ 2 phương án đúng (phương án trùng nhau, khác hoa thường…) không nên đưa ra trong chat."""
    if exercise["type"] not in ("choose", "mcq4"):
        return True
    options = exercise.get("options") or []
    return sum(grade(exercise, i) for i in range(len(options))) == 1
