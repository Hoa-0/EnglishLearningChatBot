"""Câu trả lời mẫu (MR6) khi không có máy phục vụ, và câu hỏi gợi ý cho từng trang.

Mỗi câu hỏi gợi ý là một cặp (nhãn hiển thị, ý định); `answer_intent` trả lời ý định bằng dữ liệu có sẵn
(quy tắc KC trong kc.yaml, chỗ sửa của bài, lý do planner, chẩn đoán) — không cần LLM.
"""
from src.chat.context import CRIT_VI

NO_LLM_FREE = ("Chưa kết nối máy phục vụ nên trợ lý chỉ trả lời được các câu hỏi gợi ý bên dưới. "
               "Bật notebooks/model_serve.ipynb và đặt TLCN_SERVE_URL để hỏi tự do.")


# --- bài tập -----------------------------------------------------------------------------------
def explain(ctx: dict) -> str:
    """Giải thích sau khi nộp: đáp án đúng, chỗ sai, quy tắc của KC (1–2 câu)."""
    lines = []
    if ctx.get("correct"):
        lines.append(f"Bạn trả lời đúng. Đáp án: {_q(ctx['key_text'])}")
    else:
        if ctx.get("answer_text") is not None:
            lines.append(f"Bạn trả lời: {_q(ctx['answer_text'])}")
        lines.append(f"Đáp án đúng: {_q(ctx['key_text'])}")
    if ctx.get("changes"):
        lines.append("Chỗ cần sửa trong câu: " + "; ".join(_change(a, b) for a, b in ctx["changes"]))
    label = ctx.get("rule_label") or f"{ctx['kc']} {ctx['kc_name']}"
    lines.append(f"Quy tắc — {label}: {ctx['rule']}")
    return "\n\n".join(lines)


def why_wrong(ctx: dict) -> str:
    """Câu mẫu cho "Vì sao…?" khi không có Qwen: khối giải thích (đáp án, quy tắc) đã hiện ngay khi mở trợ lý, nên ở
    đây chỉ chỉ ra chỗ sai, cách nhận ra và một ví dụ khác — không lặp lại khối đó."""
    lines = []
    if ctx.get("changes"):
        lines.append("Chỗ khác nhau giữa câu của bạn và đáp án: " + "; ".join(_change(a, b) for a, b in ctx["changes"]))
    if ctx.get("hint"):
        lines.append(f"Cách nhận ra: {ctx['hint']}")
    if ctx.get("example"):
        wrong, right = ctx["example"]
        lines.append(f"Một câu tương tự: {_q(wrong)} → {_q(right)}")
    return "\n\n".join(lines) or explain(ctx)


def explain_essay(ctx: dict) -> str:
    """Giải thích một lỗi trên bài viết bằng dữ kiện có sẵn: chỗ sửa, quy tắc và nguyên nhân thường gặp của KC."""
    lines = [f"Chỗ sửa: {_change(ctx['orig'], ctx['correction'])}", f"Câu sau khi sửa: {_q(ctx['corrected_sentence'])}"]
    if ctx.get("kc"):
        lines.append(f"Quy tắc — {ctx['label']}: {ctx['rule']}")
        lines.append(f"Nguyên nhân thường gặp: {ctx['cause']}")
    else:
        lines.append("Chỉnh sửa này không thuộc kỹ năng nào trong lộ trình; mô hình đề xuất để câu tự nhiên hơn.")
    return "\n\n".join(lines)


def followup_head(ctx: dict) -> str:
    """Mở đầu câu trả lời khi người học hỏi tiếp về lỗi vừa giải thích: chỉ nhắc chỗ sửa, quy tắc đã có ở lượt trước."""
    return f"Về chỗ sửa {_change(ctx['orig'], ctx['correction'])}:"


def _change(a: str, b: str) -> str:
    if not a:
        return f"thêm {_q(b)}"
    if not b:
        return f"bỏ {_q(a)}"
    return f"{_q(a)} → {_q(b)}"


def hint(ctx: dict) -> str:
    """Gợi ý trước khi trả lời: chỉ nêu KC và hướng suy nghĩ, không có từ cụ thể của đáp án."""
    return f"Bài này luyện {ctx['kc']} {ctx['kc_name']}. {ctx['hint']}"


def safe_hint(ctx: dict) -> str:
    """Gợi ý dự phòng cuối cùng (khi cả mẫu cũng trùng đáp án)."""
    return f"Bài này luyện {ctx['kc']} {ctx['kc_name']}. Đọc kỹ đề và xét lại từng chỗ có thể sai."


def exercise_suggestions(ctx: dict) -> list[tuple[str, str]]:
    first = ("Vì sao đáp án này đúng?", "why") if ctx.get("correct") else ("Vì sao câu trả lời của tôi sai?", "why")
    return [first, (f"Quy tắc về {ctx['kc_name'].lower()} là gì?", "rule"),
            ("Cho tôi thêm một ví dụ khác", "example"), ("Vì sao tôi được giao bài này?", "why_this")]


def answer_exercise(intent: str, ctx: dict) -> str:
    if intent == "why":
        return why_wrong(ctx)
    if intent == "rule":
        label = ctx.get("rule_label") or f"{ctx['kc']} {ctx['kc_name']}"
        return f"{label}: {ctx['rule']}\n\nMô tả kỹ năng ({ctx['kc']} {ctx['kc_name']}): {ctx['description']}"
    if intent == "example":
        if ctx.get("example"):
            wrong, right = ctx["example"]
            return (f"Một câu lỗi thật khác của người học, cùng KC {ctx['kc_name'].lower()}:\n\n"
                    f"- Sai: {_q(wrong)}\n- Đúng: {_q(right)}\n\nQuy tắc: {ctx['rule']}")
        return f"Chưa có câu ví dụ khác cho KC này trong kho. Quy tắc: {ctx['rule']}"
    if intent == "why_this":
        return ctx.get("reason") or "Không có thông tin về lý do chọn bài này."
    raise ValueError(f"Ý định lạ: {intent}")


# --- bài viết (trang Chẩn đoán, Viết lại) ----------------------------------------------------------
def diagnose_suggestions(ctx: dict) -> list[tuple[str, str]]:
    out = [("Lỗi nào trong bài của tôi nên sửa trước?", "diag_errors"),
           ("Vì sao các tiêu chí này được chọn làm mục tiêu?", "diag_goals")]
    if ctx["goal_kcs"]:
        k = _weakest(ctx)
        out.append((f"{k} {ctx['kcs'][k]['name']} là gì?", "diag_rule"))
    out.append(("Lộ trình sẽ luyện gì trước?", "diag_path"))
    return out


def rewrite_suggestions(ctx: dict) -> list[tuple[str, str]]:
    return [("Bài viết lại của tôi tiến bộ ở tiêu chí nào?", "rw_progress"),
            ("Vì sao có tiêu chí bị giảm điểm?", "rw_drop"), ("Tôi nên luyện gì tiếp?", "rw_next")]


def answer_essay(intent: str, ctx: dict) -> str:
    kcs = ctx["kcs"]
    if intent == "diag_errors":
        if ctx["counts"]:
            top = sorted(ctx["counts"], key=lambda k: (-ctx["counts"][k], int(k[1:])))[:3]
            lines = ["Các KC có nhiều lỗi nhất trong bài:"]
            for k in top:
                ex = [e for e in ctx["edits"] if e["kc"] == k][:2]
                eg = "; ".join(f"{_q(e['orig'] or '∅')} → {_q(e['correction'] or '∅')}" for e in ex)
                lines.append(f"- {k} {kcs[k]['name']}: {ctx['counts'][k]} lỗi" + (f" (ví dụ: {eg})" if eg else ""))
            lines.append(f"\nNên sửa trước {top[0]} {kcs[top[0]]['name']}: {kcs[top[0]].get('rule', '')}")
            return "\n".join(lines)
        if ctx["has_diag"]:
            return "Mô hình sửa câu không tìm thấy lỗi nào thuộc các KC trong bài này."
        return ("Chưa có chẩn đoán lỗi theo từng câu (cần máy phục vụ). Theo điểm DeBERTa, tiêu chí thấp nhất là "
                + _lowest_crit(ctx) + "; hãy bắt đầu từ các KC cần luyện của tiêu chí đó.")
    if intent == "diag_goals":
        low = [c for c in ctx["goal_criteria"] if ctx["scores"][c] < ctx["threshold"]]
        if low:
            why = f"có điểm dưới ngưỡng {ctx['threshold']}"
        else:
            why = f"không tiêu chí nào dưới {ctx['threshold']}, nên chọn các tiêu chí thấp nhất"
        return ("Tiêu chí mục tiêu: " + ", ".join(f"{CRIT_VI[c]} ({ctx['scores'][c]:.2f})" for c in ctx["goal_criteria"])
                + f" — vì {why}. Điểm có sai số khoảng ±0,47 nên chỉ là ước lượng.")
    if intent == "diag_rule":
        k = _weakest(ctx)
        return f"{k} {kcs[k]['name']}: {kcs[k].get('rule', '')}\n\nMô tả kỹ năng: {kcs[k].get('description', '')}"
    if intent == "diag_path":
        return ctx.get("next_reason") or "Lộ trình chưa bắt đầu. Bấm “Bắt đầu lộ trình” để planner chọn bài đầu tiên."
    if intent in ("rw_progress", "rw_drop"):
        if not ctx.get("second_scores"):
            return "Bạn chưa có bài viết lại."
        d = {c: ctx["second_scores"][c] - ctx["scores"][c] for c in ctx["scores"]}
        if intent == "rw_progress":
            up = sorted((c for c in d if d[c] > 0), key=lambda c: -d[c])
            return ("Tăng điểm: " + ", ".join(f"{CRIT_VI[c]} {d[c]:+.2f}" for c in up) + "." if up
                    else "Không tiêu chí nào tăng điểm.") + (
                " Mỗi tiêu chí có sai số khoảng ±0,47 điểm, nên thay đổi nhỏ hơn mức này có thể chỉ do dao động.")
        down = sorted((c for c in d if d[c] < 0), key=lambda c: d[c])
        if not down:
            return "Không tiêu chí nào giảm điểm."
        return ("Giảm điểm: " + ", ".join(f"{CRIT_VI[c]} {d[c]:+.2f}" for c in down) + ". Điểm DeBERTa của hai bài "
                "viết khác nhau dao động khoảng ±0,47 mỗi tiêu chí dù trình độ không đổi; đề, độ dài và nội dung bài "
                "cũng ảnh hưởng. Một lần đo chưa đủ kết luận bạn kém đi.")
    if intent == "rw_next":
        weak = sorted(ctx["mastery"], key=lambda k: (ctx["mastery"][k], int(k[1:])))[:3]
        return "Các KC có mức thành thạo thấp nhất hiện nay: " + ", ".join(
            f"{k} {kcs[k]['name']} ({ctx['mastery'][k]:.2f})" for k in weak) + ". Có thể làm vòng mới với các KC này."
    raise ValueError(f"Ý định lạ: {intent}")


def _weakest(ctx: dict) -> str:
    return min(ctx["goal_kcs"], key=lambda k: (ctx["mastery"][k], int(k[1:])))


def _lowest_crit(ctx: dict) -> str:
    c = min(ctx["scores"], key=ctx["scores"].get)
    return f"{CRIT_VI[c]} ({ctx['scores'][c]:.2f})"


def _q(s: str) -> str:
    return f"“{s}”" if "\n" not in s else "\n" + s


# --- trợ lý đa lượt (src/chat/tutor.py) -----------------------------------------------------------
OFF_TOPIC = ("Mình là trợ lý học tiếng Anh nên chỉ giúp được các câu hỏi về tiếng Anh: lỗi trong bài, ngữ pháp, "
             "từ vựng, bài luyện. Bạn thử hỏi về một lỗi hoặc một điểm ngữ pháp nhé.")
CONVERSATION = ("Chế độ luyện trò chuyện bằng tiếng Anh sẽ có ở trang Giao tiếp. Trong lúc chờ, bạn có thể hỏi mình "
                "về lỗi trong bài hoặc xin bài luyện thêm.")
NO_KB_NOTE = "Không tìm thấy nội dung trong kho tri thức; câu trả lời dưới đây do mô hình sinh."
NO_KB_NO_LLM = ("Mình chưa tìm thấy nội dung phù hợp trong kho tri thức, và chưa kết nối máy phục vụ nên chưa trả lời "
                "tự do được. Bạn thử tra ở trang Ngữ pháp hoặc Từ vựng, hoặc hỏi lại bằng từ khóa khác.")
NO_LLM_NOTE = "_(Chưa kết nối máy phục vụ nên đây là câu trả lời mẫu dựng từ dữ liệu.)_"
NO_LEAK = ("Mình không nêu đáp án của bài bạn đang làm. Hãy thử tự làm trước, cần thì bấm Gợi ý ở bài đó nhé.")


def out_of_range(n_objects: int, requested: int | None) -> str:
    if n_objects == 0:
        return "Bài này chưa có lỗi nào được đánh số, nên mình chưa biết bạn hỏi lỗi nào."
    asked = f" (bạn hỏi lỗi số {requested})" if requested else ""
    return f"Bài này có {n_objects} lỗi được đánh số 1–{n_objects}{asked}. Bạn muốn hỏi lỗi số mấy?"


def which_error(labels: list[str]) -> str:
    """labels: mô tả lỗi theo thứ tự (1-based)."""
    if not labels:
        return "Bạn muốn hỏi về lỗi nào? Hiện chưa có lỗi nào được đánh số trên màn hình."
    shown = "\n".join(f"{i}. {lab}" for i, lab in enumerate(labels[:5], 1))
    more = f"\n… và {len(labels) - 5} lỗi khác." if len(labels) > 5 else ""
    return f"Bạn muốn hỏi lỗi số mấy? Ví dụ: “lỗi thứ hai sai ở đâu?”\n\n{shown}{more}"


def examples(label: str, pairs: list[tuple[str, str]], bank_pair: tuple[str, str] | None) -> str:
    lines = [f"Ví dụ về {label}:"] + [f"- ✗ {w} → ✓ {r}" for w, r in pairs]
    if bank_pair:
        lines.append(f"- ✗ {bank_pair[0]} → ✓ {bank_pair[1]} (câu thật của người học)")
    return "\n".join(lines)


def drill_opening(label: str) -> str:
    return f"Mình mở một lượt luyện “{label}” ngay dưới đây. Làm xong bài nào thì bấm Câu tiếp theo."
