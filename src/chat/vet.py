"""Kiểm tra lời Qwen giải thích một lỗi trước khi hiện cho người học (trượt thì chỉ hiện nội dung đã kiểm).

    out, reasons = vet(text, orig, correction, verified_text, rules)    # out = None khi trượt

- bỏ các dòng ví dụ do mô hình tự đặt (dòng có ✗/✓, dòng bắt đầu bằng "Ví dụ") — ví dụ chỉ lấy từ dữ liệu đã kiểm;
- phải nhắc chữ bị sửa (`orig` hoặc `correction`), so nguyên từ, không phân biệt hoa thường và dấu;
- không có cụm phủ nhận chỗ sửa ("vẫn đúng", "không sai"...);
- không dùng thuật ngữ ngữ pháp (danh sách trong config/chat_vet.yaml) nào ngoài các thuật ngữ có trong nội dung đã kiểm
  của KC (quy tắc, nguyên nhân, gợi ý, thẻ ngữ pháp đã kiểm). Thuật ngữ so theo cụm dài nhất trước.
"""
import re
from functools import lru_cache

import yaml

from src.config import CONFIG_DIR
from src.kb.search import strip_accents

RULES_PATH = CONFIG_DIR / "chat_vet.yaml"
_EXAMPLE_LINE = re.compile(r"^\s*[-*•]?\s*(vi du|example)\b")


@lru_cache(maxsize=1)
def load_vet_rules(path=RULES_PATH) -> dict[str, list[str]]:
    data = yaml.safe_load(open(path, encoding="utf-8")) or {}
    return {"denials": list(data.get("denials") or []), "grammar_terms": list(data.get("grammar_terms") or [])}


@lru_cache(maxsize=None)
def verified_text(kc: str) -> str:
    """Nội dung đã kiểm của một KC: mô tả, quy tắc, gợi ý, nguyên nhân (kc.yaml) và các ý, lời giải thích ví dụ của thẻ
    ngữ pháp đã kiểm (thẻ chưa kiểm chỉ dùng phần kc.yaml). KC không có → chuỗi rỗng."""
    from src.config import load_kcs
    from src.kb.grammar import load_cards_from_config
    k = next((x for x in load_kcs() if x["code"] == kc), None)
    if k is None:
        return ""
    parts = [k.get("label_vi") or "", k.get("description") or "", k.get("rule") or "", k.get("hint") or "",
             k.get("cause_vi") or "", (k.get("explain_example") or {}).get("explanation") or ""]
    card = next((c for c in load_cards_from_config() if c["kc"] == kc and c["reviewed"]), None)
    if card:
        parts += card["points"] + [p.get("explanation") or "" for p in card["pairs"]]
    return "\n".join(x for x in parts if x)


def _norm(text: str) -> str:
    return " " + re.sub(r"[^\w'+-]+", " ", strip_accents((text or "").lower())).strip() + " "


def _terms_in(text: str, terms: list[str]) -> set[str]:
    """Thuật ngữ có trong văn bản, cụm dài nhất trước (cụm đã khớp bị xóa để cụm ngắn hơn bên trong không khớp lại)."""
    t, found = _norm(text), set()
    for term in sorted(terms, key=lambda x: -len(_norm(x))):
        n = _norm(term)
        if n.strip() and n in t:
            found.add(term)
            t = t.replace(n, " | ")
    return found


def allowed_terms(verified_text: str, rules: dict) -> set[str]:
    return _terms_in(verified_text, rules["grammar_terms"])


def _mentions(text: str, word: str) -> bool:
    w = _norm(word).strip()
    return bool(w) and f" {w} " in _norm(text)


def strip_examples(text: str) -> str:
    keep = [ln for ln in (text or "").splitlines()
            if "✗" not in ln and "✓" not in ln and not _EXAMPLE_LINE.match(strip_accents(ln.lower()))]
    return "\n".join(keep).strip()


def vet(text: str, orig: str, correction: str, verified_text: str, rules: dict,
        check_terms: bool = True) -> tuple[str | None, list[str]]:
    """check_terms=False cho lời giải thích "vì sao" của các KC trong chat.llm_explain_kcs: hiệu chỉnh trên lời đã
    chấm tay (scripts/calibrate_chat_vet.py) cho thấy kiểm tra thuật ngữ chặn lời đúng nhiều như lời sai."""
    out = strip_examples(text)
    if not out:
        return None, ["empty"]
    reasons = [f"denial:{d}" for d in rules["denials"] if _norm(d) in _norm(out)]
    if check_terms:
        ok_terms = allowed_terms(verified_text, rules)
        reasons += [f"term:{t}" for t in sorted(_terms_in(out, rules["grammar_terms"]) - ok_terms)]
    if (orig or correction) and not (_mentions(out, orig) or _mentions(out, correction)):
        reasons.append("no_mention")
    return (None, reasons) if reasons else (out, [])


def vet_paraphrase(text: str, source: str, rules: dict) -> tuple[str | None, list[str]]:
    """Bản Qwen diễn đạt lại một đoạn nội dung đã kiểm: bỏ ví dụ tự đặt, không phủ nhận chỗ sửa, không dùng thuật ngữ
    ngữ pháp nào không có trong chính đoạn nguồn (không cần nhắc chữ bị sửa: đoạn nguồn có thể là mẹo, quy tắc)."""
    return vet(text, "", "", source, rules, check_terms=True)
