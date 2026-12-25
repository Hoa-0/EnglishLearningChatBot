"""Nhận diện ý định câu hỏi của người học: luật từ khóa (config/chat_intents.yaml) trước, Qwen phân loại khi luật
không khớp, mặc định là câu hỏi kiến thức (máy phục vụ tắt hoặc Qwen trả nhãn lạ)."""
import re

import yaml

from src.config import CONFIG_DIR
from src.kb.search import strip_accents

INTENTS = ("about_error", "explain_more", "example", "similar_exercise", "knowledge", "conversation", "off_topic")
ORDER = ("off_topic", "conversation", "similar_exercise", "example", "explain_more", "about_error", "knowledge")
RULES_PATH = CONFIG_DIR / "chat_intents.yaml"


def load_rules(path=RULES_PATH) -> dict[str, list[str]]:
    """Ý định → các cụm từ (đã bỏ dấu, viết thường); khóa `learning_cues` giữ riêng; `followup_kinds`: dạng câu hỏi thêm
    về một lỗi → các cụm từ. Khóa khác (như `query_stopwords`
    của grounding.py) không phải nhóm luật nên bị bỏ."""
    data = yaml.safe_load(open(path, encoding="utf-8")) or {}
    keep = set(INTENTS) | {"learning_cues"}
    out = {k: [strip_accents(str(p).lower()) for p in v or []] for k, v in data.items() if k in keep}
    out["followup_kinds"] = {kind: [strip_accents(str(p).lower()) for p in v or []]
                             for kind, v in (data.get("followup_kinds") or {}).items()}
    return out


def _norm(text: str) -> str:
    return " " + re.sub(r"[^\w']+", " ", strip_accents((text or "").lower())).strip() + " "


def _has(text: str, phrases: list[str]) -> bool:
    return any(f" {p} " in text for p in phrases)


def classify_rules(question: str, has_ref: bool, rules: dict) -> str | None:
    t = _norm(question)
    for intent in ORDER:
        if intent == "off_topic" and _has(t, rules.get("learning_cues", [])):
            continue
        if _has(t, rules.get(intent, [])):
            # "lỗi thứ hai nghĩa là gì": có nhắc lỗi thì câu hỏi kiến thức chung là hỏi về lỗi đó
            return "about_error" if intent == "knowledge" and has_ref else intent
    return "about_error" if has_ref else None


def classify(question: str, has_ref: bool, bot, rules: dict) -> tuple[str, str]:
    """(ý định, cách nhận: rule | llm | default)."""
    intent = classify_rules(question, has_ref, rules)
    if intent:
        return intent, "rule"
    if getattr(bot, "llm", None) is not None:
        label = bot.classify_intent(question)
        if label in INTENTS:
            return label, "llm"
    return "knowledge", "default"
