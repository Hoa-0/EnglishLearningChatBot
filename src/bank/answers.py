"""Câu trả lời chắc chắn đúng / chắc chắn sai cho một bài tập — dùng cho người học giả lập
(test, scripts/try_bank.py --auto, bộ mô phỏng ngày 9). `ex` là bài đã giải mã JSON (options, answer)."""


def right_answer(ex: dict):
    ans = ex["answer"]
    if ex["type"] == "order":
        return [ex["options"].index(s) for s in ans]
    return ans[0] if isinstance(ans, list) else ans


def wrong_answer(ex: dict):
    opts = ex.get("options")
    if ex["type"] == "order":
        return list(range(len(opts)))                 # giữ thứ tự đã xáo, luôn khác đáp án
    if opts:
        return next(o for o in opts if o != ex["answer"])
    return ex["prompt"] if ex["type"] == "fix" else "xyz"
