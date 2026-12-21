"""Luồng trả lời chung của trợ lý cho mọi khung chat (bài viết, bài luyện, trang /tutor).

    reply = respond(question, mode=..., objects=..., focus=..., history=..., ...)

1. giải tham chiếu bằng luật (src/chat/refs.py) — số ngoài khoảng trả câu mẫu, không gọi mô hình;
2. nhận ý định (src/chat/intent.py);
3. xử lý theo ý định — lỗi: câu mẫu trước, lời Qwen sau (có nhãn); kiến thức: căn cứ từ kho tri thức (nguồn trong
   meta), không có căn cứ thì ghi rõ do mô hình sinh; ví dụ: lấy từ dữ liệu; xin bài: trả action "drill" để server mở
   lượt luyện thêm; ngoài phạm vi / trò chuyện: câu mẫu;
4. hậu kiểm: lời Qwen chứa đáp án bài đang chờ thì thay bằng câu mẫu; cắt độ dài.
Chỉ sinh văn bản: không ghi DB (trừ maybe_summarize ghi chat_memory), không đổi mastery hay lộ trình.
"""
import sqlite3
from dataclasses import dataclass, field

from src.bkt.store import get_mastery
from src.chat import store, templates
from src.chat.bot import ASK_ABOUT_ERROR, ASK_EXPLAIN_MORE, ASK_FREE, ASK_KNOWLEDGE, LLM_LABEL, leaks
from src.chat.context import context_text, essay_edit_text, example_for_kc, kc_info
from src.chat.grounding import Grounding, ground_kc, ground_question, template_answer
from src.chat.intent import classify
from src.chat.refs import ChatObject, Resolution, resolve


@dataclass
class Reply:
    text: str
    source: str                       # "llm" | "template"
    meta: dict = field(default_factory=dict)
    focus: int | None = None


def _object_text(o: ChatObject) -> str:
    return essay_edit_text(o.ctx) if o.kind == "edit" else context_text(o.ctx)


def _kc_from_question(con, index_all, question: str, settings: dict) -> str | None:
    g = ground_question(con, index_all, question, settings)
    return g.kcs[0] if g.kcs else None


def respond(question: str, *, mode: str, user_id: str, context_text: str, objects: list[ChatObject],
            focus: int | None, history: list[dict], summary: str | None, answer_keys: list[str],
            con: sqlite3.Connection, index_all, bot, settings: dict, rules: dict,
            focus_explicit: bool = False) -> Reply:
    """focus_explicit: người học vừa bấm "Hỏi thêm trợ lý" trên thẻ lỗi số `focus` — câu hỏi không nhắc lỗi nào
    khác thì hiểu là hỏi về lỗi đó."""
    cfg = settings["chat"]
    numbered = [o for o in objects if o.n is not None]
    res = resolve(question, objects, focus)
    if focus_explicit and not res.mentioned and focus is not None:
        card = next((o for o in numbered if o.n == focus), None)
        if card is not None:
            res = Resolution(card, focus, False, True)
    target = res.target
    if target is None and mode == "exercise":            # khung bài luyện: mặc định nói về bài đang xem
        target = next((o for o in objects if o.n is None), None)
    new_focus = target.n if target is not None and target.n is not None else focus
    meta = {"intent": None, "method": None, "refs": {"n": target.n} if target is not None and target.n else None,
            "sources": [], "action": None}

    if res.out_of_range:
        meta.update(intent="about_error", method="rule", out_of_range=True)
        return Reply(templates.out_of_range(len(numbered), res.requested), "template", meta, focus)

    intent, method = classify(question, res.mentioned, bot, rules)
    if intent in ("about_error", "explain_more") and target is None and not numbered:
        intent = "knowledge"                 # chưa có lỗi nào trên màn hình: "chưa hiểu cách dùng the" là hỏi kiến thức
    meta.update(intent=intent, method=method)
    llm_text, base, source = None, "", "template"

    if intent in ("off_topic", "conversation"):
        base = templates.OFF_TOPIC if intent == "off_topic" else templates.CONVERSATION

    elif intent in ("about_error", "explain_more"):
        if target is None:
            base = templates.which_error([o.label for o in numbered])
        else:
            g = ground_kc(con, target.kc) if target.kc else Grounding()
            meta["sources"] = g.sources
            base = templates.explain_essay(target.ctx) if target.kind == "edit" else templates.explain(target.ctx)
            ask = ASK_EXPLAIN_MORE if intent == "explain_more" else ASK_ABOUT_ERROR
            llm_text = bot.answer(f"{context_text}\n\nLỗi đang bàn:\n{_object_text(target)}",
                                  f"{ask}\nCâu hỏi của người học: {question}", history, summary, g.context)
            if llm_text and history and target.n is not None and target.n == focus and target.kind == "edit":
                base = templates.followup_head(target.ctx)   # lỗi vừa bàn ở lượt trước: không in lại quy tắc

    elif intent == "example":
        kc = target.kc if target is not None else _kc_from_question(con, index_all, question, settings)
        if kc is None:
            intent = meta["intent"] = "knowledge"
        else:
            k = kc_info()[kc]
            pairs = [(k["example_wrong"], k["example_right"])]
            if k.get("explain_example"):
                pairs.append((k["explain_example"]["wrong"], k["explain_example"]["right"]))
            bank = example_for_kc(con, kc, seed=question)
            if bank and answer_keys and leaks(bank[1], answer_keys):     # trùng bài đang chờ: không đưa đáp án ra
                bank = None
            base = templates.examples(k.get("label_vi") or k["name"], pairs, bank)
            meta["sources"] = ground_kc(con, kc).sources

    elif intent == "similar_exercise":
        kc = target.kc if target is not None and target.kc else _kc_from_question(con, index_all, question, settings)
        if kc is None:
            mastery = get_mastery(con, user_id)
            kc = min(mastery, key=mastery.get) if mastery else None
        if kc is None:
            base = "Hãy viết bài chẩn đoán trước để mình biết nên luyện kỹ năng nào."
        else:
            k = kc_info()[kc]
            base = templates.drill_opening(k.get("label_vi") or k["name"])
            meta["action"] = {"type": "drill", "kc": kc}

    if intent == "knowledge":
        g = ground_question(con, index_all, question, settings, kc_hint=target.kc if target is not None else None)
        if g.context:
            meta["sources"] = g.sources
            out = bot.answer(context_text, ASK_KNOWLEDGE + question, history, summary, g.context)
            if out:
                base, source = out, "llm"
                llm_text = None
            else:
                base = template_answer(g)
        else:
            out = bot.answer(context_text, ASK_FREE + question, history, summary, "")
            if out:
                base, llm_text = templates.NO_KB_NOTE, out
            else:
                base = templates.NO_KB_NO_LLM

    if source == "llm" and answer_keys and leaks(base, answer_keys):
        base, source = templates.NO_LEAK, "template"
    if llm_text:
        if answer_keys and leaks(llm_text, answer_keys):
            llm_text = templates.NO_LEAK
        else:
            source = "llm"
    text = f"{base}\n\n{LLM_LABEL}\n\n{llm_text}" if llm_text else base
    if getattr(bot, "llm", None) is None and intent in ("about_error", "explain_more", "knowledge") \
            and text != templates.NO_KB_NO_LLM:
        text += f"\n\n{templates.NO_LLM_NOTE}"
    return Reply(text[: int(cfg["max_reply_chars"])], source, meta, new_focus)


def maybe_summarize(con: sqlite3.Connection, user_id: str, thread: str, messages: list[dict], bot,
                    settings: dict) -> None:
    """Quá 2·summarize_after tin chưa tóm tắt: tóm tắt phần cũ hơn 2·history_turns tin cuối (gộp bản tóm tắt
    trước), lưu chat_memory. Không có máy phục vụ hoặc lỗi: bỏ qua, lần sau thử lại."""
    if getattr(bot, "llm", None) is None:
        return
    cfg = settings["chat"]
    mem = store.get_memory(con, thread)
    upto = mem["summary_upto"] or 0
    fresh = [m for m in messages if m["id"] > upto]
    if len(fresh) <= 2 * int(cfg["summarize_after"]):
        return
    keep = 2 * int(cfg["history_turns"])
    older = fresh[:-keep] if keep else fresh
    if not older:
        return
    out = bot.summarize(mem["summary"], [{"role": m["role"], "text": m["text"]} for m in older])
    if out:
        store.save_memory(con, user_id, thread, summary=out.strip(), summary_upto=older[-1]["id"])
