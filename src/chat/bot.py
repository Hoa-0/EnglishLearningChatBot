"""ChatBot (MR6): Qwen trên máy phục vụ (POST /chat, tắt adapter GEC) nếu có, không thì câu trả lời mẫu.

    bot = ChatBot(llm=serve.chat if serve else None)
    text, source = bot.explain(ctx)            # câu mẫu + lời Qwen ("llm") hoặc chỉ câu mẫu ("template")
    text, source = bot.hint(ctx_hidden)        # ctx dựng với reveal=False; chặn mọi gợi ý chứa đáp án
    text, source = bot.ask_intent("rule", ctx) / bot.ask("câu hỏi tự do", ctx, history)
Chỉ sinh văn bản: không ghi DB, không đổi mastery hay lộ trình. Gọi Qwen lỗi thì quay về mẫu và ghi
`bot.last_error`.
"""
import re

from src.chat import templates
from src.chat.context import context_text, essay_edit_text, essay_text, normalize
from src.config import load_settings

SYSTEM = ("Bạn là trợ lý giúp người Việt học viết tiếng Anh. Trả lời bằng tiếng Việt, ngắn gọn (tối đa khoảng "
          "120 từ), giữ nguyên các câu và từ tiếng Anh. Chỉ dựa vào ngữ cảnh được cung cấp, không bịa thêm điểm "
          "số hay lỗi. Bạn không chấm điểm và không thay đổi lộ trình học.")
ASK_EXPLAIN = ("Giải thích ngắn gọn vì sao đáp án đúng là như trên; nếu người học trả lời sai, chỉ ra chỗ sai. "
               "Nêu quy tắc liên quan trong 1–2 câu.")
ASK_HINT = ("Đưa ra MỘT gợi ý ngắn (1–2 câu) giúp người học tự tìm ra đáp án. Tuyệt đối không nêu đáp án, không "
            "viết lại câu đúng, không cho biết phương án nào đúng, không nêu từ cần điền.")
ASK_EXPLAIN_ESSAY = ("Giải thích ngắn gọn (2–4 câu) vì sao chỗ này trong câu của người học cần sửa như trên, dựa vào "
                     "quy tắc đã cho. Không nêu thêm lỗi khác.")
LLM_LABEL = "**Trợ lý giải thích thêm** _(do mô hình sinh, có thể chưa chính xác)_:"


def leaks(text: str, key_values: list[str]) -> bool:
    """Văn bản có chứa đáp án không: đáp án dài (≥ 3 từ) so chuỗi đã chuẩn hóa; đáp án ngắn so nguyên từ."""
    t = normalize(text)
    for v in key_values:
        nv = normalize(v)
        if not nv:
            continue
        if len(nv.split()) >= 3:
            if nv in t:
                return True
        elif re.search(rf"(?<![\w'])({re.escape(nv)})(?![\w'])", t):
            return True
    return False


class ChatBot:
    def __init__(self, llm=None, cfg: dict | None = None):
        self.llm = llm
        self.cfg = (cfg or load_settings()).get("chat") or {}
        self.last_error: str | None = None

    # --- gọi Qwen ----------------------------------------------------------------------
    def _llm(self, context: str, request: str, history: list[dict] | None = None) -> str | None:
        if self.llm is None:
            return None
        msgs = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": f"Ngữ cảnh:\n{context}"},
                {"role": "assistant", "content": "Tôi đã đọc ngữ cảnh."}]
        n = int(self.cfg.get("history_turns", 6))
        for h in (history or [])[-2 * n:] if n > 0 else []:
            msgs.append({"role": h["role"], "content": h["text"]})
        msgs.append({"role": "user", "content": request})
        try:
            self.last_error = None
            return self.llm(msgs, max_new_tokens=int(self.cfg.get("max_new_tokens", 320)))
        except (RuntimeError, ValueError) as e:
            self.last_error = str(e)
            return None

    # --- bài tập -----------------------------------------------------------------------
    def explain(self, ctx: dict) -> tuple[str, str]:
        """Luôn hiện câu mẫu (dữ kiện từ dữ liệu: đáp án, chỗ sửa, quy tắc) trước; lời Qwen (nếu có) thêm
        bên dưới với nhãn riêng — đánh giá cho thấy Qwen giải thích sai khoảng 1/3 trường hợp."""
        base = templates.explain(ctx)
        out = self._llm(context_text(ctx), ASK_EXPLAIN)
        return (f"{base}\n\n{LLM_LABEL}\n\n{out}", "llm") if out else (base, "template")

    def explain_essay(self, ctx: dict) -> tuple[str, str]:
        """Giải thích một lỗi trên bài viết: câu mẫu trước, lời Qwen sau (có nhãn). Qwen nhận thêm một ví dụ giải
        thích mẫu của cùng KC (few-shot) để giữ đúng giọng và độ dài."""
        base = templates.explain_essay(ctx)
        context = essay_edit_text(ctx)
        ex = ctx.get("example")
        if ex:
            context = (f"Ví dụ giải thích mẫu cho kỹ năng này:\nCâu sai: {ex['wrong']}\nCâu đúng: {ex['right']}\n"
                       f"Giải thích: {ex['explanation']}\n\n{context}")
        out = self._llm(context, ASK_EXPLAIN_ESSAY)
        return (f"{base}\n\n{LLM_LABEL}\n\n{out}", "llm") if out else (base, "template")

    def hint(self, ctx: dict) -> tuple[str, str]:
        """ctx phải dựng với reveal=False. Gợi ý nào chứa đáp án (so chuỗi) bị thay bằng mẫu."""
        if ctx.get("reveal"):
            raise ValueError("Gợi ý phải dùng ngữ cảnh không có đáp án (reveal=False)")
        out = self._llm(context_text(ctx), ASK_HINT)
        if out and not leaks(out, ctx["key_values"]):
            return out, "llm"
        if out:
            self.last_error = "gợi ý của mô hình chứa đáp án, đã thay bằng mẫu"
        for text in (templates.hint(ctx), templates.safe_hint(ctx)):
            if not leaks(text, ctx["key_values"]):
                return text, "template"
        return f"Bài này luyện {ctx['kc']}.", "template"

    def ask_intent(self, intent: str, ctx: dict, label: str, essay: bool = False) -> tuple[str, str]:
        """Câu hỏi gợi ý: Qwen trả lời nếu có, không thì mẫu theo ý định."""
        out = self._llm(essay_text(ctx) if essay else context_text(ctx), label)
        if out:
            return out, "llm"
        fn = templates.answer_essay if essay else templates.answer_exercise
        return fn(intent, ctx), "template"

    def ask(self, question: str, ctx: dict, history: list[dict] | None = None,
            essay: bool = False) -> tuple[str, str]:
        out = self._llm(essay_text(ctx) if essay else context_text(ctx), question, history)
        if out:
            return out, "llm"
        return templates.NO_LLM_FREE, "template"
