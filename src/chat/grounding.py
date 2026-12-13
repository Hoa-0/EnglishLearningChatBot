"""Căn cứ từ kho tri thức (P4) cho câu trả lời của trợ lý, kèm nguồn.

- Kỹ năng (KC): phần trong config/kc.yaml (quy tắc, hai cặp ví dụ, nguyên nhân) đã hiện ở giao diện nên luôn dùng
  được, nguồn ghi "Kỹ năng: <tên>" không link. Thẻ ngữ pháp đã kiểm tay thêm các ý chính, cặp ví dụ thêm và link
  /grammar/<KC>. Thẻ chưa kiểm không bao giờ đưa nguyên văn.
- Từ vựng: định nghĩa tiếng Anh NGSL, từ loại, cấp; nghĩa tiếng Việt chỉ khi đã kiểm tay.
"""
import re
import sqlite3
from dataclasses import dataclass, field

from src.config import load_kcs
from src.kb.search import strip_accents
from src.kb.search import Index
from src.kb.store import get_card, get_word, lemma_of


@dataclass
class Grounding:
    context: str = ""
    sources: list[dict] = field(default_factory=list)   # {"label", "url" | None, "kc" | "word"}
    kcs: list[str] = field(default_factory=list)
    words: list[str] = field(default_factory=list)
    templates: list[str] = field(default_factory=list)  # câu mẫu của từng mục, theo thứ tự

    def __add__(self, other: "Grounding") -> "Grounding":
        return Grounding("\n\n".join(x for x in (self.context, other.context) if x),
                         self.sources + [s for s in other.sources if s not in self.sources],
                         self.kcs + [k for k in other.kcs if k not in self.kcs],
                         self.words + [w for w in other.words if w not in self.words],
                         self.templates + other.templates)


def _kcs() -> dict:
    return {k["code"]: k for k in load_kcs()}


def ground_kc(con: sqlite3.Connection, kc: str) -> Grounding:
    k = _kcs().get(kc)
    if k is None:
        return Grounding()
    label = k.get("label_vi") or k["name"]
    pairs = [(k["example_wrong"], k["example_right"])]
    if k.get("explain_example"):
        pairs.append((k["explain_example"]["wrong"], k["explain_example"]["right"]))
    card = get_card(con, kc)                         # chỉ thẻ đã kiểm
    points = card["points"] if card else []
    if card:
        pairs += [(p["wrong"], p["right"]) for p in card["pairs"][len(pairs):]]
    lines = [f"Kỹ năng: {label}", f"Quy tắc: {k['rule']}"] + [f"- {p}" for p in points]
    lines += [f"Ví dụ: ✗ {w} → ✓ {r}" for w, r in pairs]
    if k.get("cause_vi"):
        lines.append(f"Người Việt hay sai vì: {k['cause_vi']}")
    source = ({"label": f"Thẻ ngữ pháp: {label}", "url": f"/grammar/{kc}", "kc": kc} if card
              else {"label": f"Kỹ năng: {label}", "url": None, "kc": kc})
    template = f"**{label}**: {k['rule']}\n\nVí dụ: ✗ {pairs[0][0]} → ✓ {pairs[0][1]}"
    return Grounding("\n".join(lines), [source], [kc], [], [template])


def ground_word(con: sqlite3.Connection, word: str) -> Grounding:
    w = get_word(con, word)
    if w is None:
        return Grounding()
    info = ", ".join(x for x in (", ".join(w["pos"]), w["cefr"]) if x)
    lines = [f"Từ: {w['word']}" + (f" ({info})" if info else ""), f"Định nghĩa (tiếng Anh): {w['definition_en']}"]
    if w.get("example_en"):
        lines.append(f"Ví dụ: {w['example_en']}")
    meaning = w["meaning_vi"] if w["meaning_vi"] and w["meaning_vi_reviewed"] else None
    if meaning:
        lines.append(f"Nghĩa tiếng Việt: {meaning}")
    template = f"**{w['word']}**" + (f" ({info})" if info else "") + f": {w['definition_en']}"
    if meaning:
        template += f"\n\nNghĩa: {meaning}"
    return Grounding("\n".join(lines), [{"label": f"Từ vựng: {w['word']}", "url": f"/vocab/{w['word']}",
                                          "word": w["word"]}], [],
                     [w["word"]], [template])


def ground_question(con: sqlite3.Connection, index_all: Index, question: str, settings: dict,
                    kc_hint: str | None = None) -> Grounding:
    """Tối đa chat.kb_top_k mục có điểm ≥ chat.kb_min_score; kc_hint (KC của lỗi đang bàn) đứng đầu."""
    cfg = settings["chat"]
    g = ground_kc(con, kc_hint) if kc_hint else Grounding()
    for w in vocab_terms(con, question, int(cfg["vocab_min_rank"])):
        g = g + ground_word(con, w)
    for h in index_all.search(search_query(question), k=int(cfg["kb_top_k"])):
        if h.score < float(cfg["kb_min_score"]):
            continue
        if h.kind == "grammar" and h.kc not in g.kcs:
            g = g + ground_kc(con, h.kc)
        elif h.kind == "vocab" and h.title not in g.words:
            g = g + ground_word(con, h.title)
    return g


def _stopwords() -> set[str]:
    from src.chat.intent import RULES_PATH
    import yaml
    words = (yaml.safe_load(open(RULES_PATH, encoding="utf-8")) or {}).get("query_stopwords") or []
    return {strip_accents(str(w).lower()) for w in words}


def search_query(question: str) -> str:
    """Bỏ từ hỏi/đệm tiếng Việt (so trên bản bỏ dấu) trước khi tìm trong kho."""
    stop = _stopwords()
    return " ".join(t for t in re.findall(r"[\w'’-]+", (question or "").lower())
                    if strip_accents(t) not in stop)


def vocab_terms(con: sqlite3.Connection, question: str, min_rank: int) -> list[str]:
    """Từ tiếng Anh trong câu hỏi có trong danh sách từ vựng (kể cả dạng chia), bỏ các từ quá thông dụng (thứ hạng
    NGSL < min_rank: the, for, have…) — "borrow nghĩa là gì" cần mục từ borrow dù chữ tiếng Việt khớp nhiều thẻ."""
    out = []
    for tok in re.findall(r"[a-z][a-z'’-]*", (question or "").lower()):
        lemma = lemma_of(con, tok)
        w = get_word(con, lemma) if lemma else None
        if w and (w["rank"] or 0) >= min_rank and lemma not in out:
            out.append(lemma)
    return out


def template_answer(g: Grounding) -> str:
    """Câu trả lời mẫu khi không có máy phục vụ: mục đầu tiên."""
    return g.templates[0] if g.templates else ""


def sources_line(g: Grounding) -> str:
    return "Nguồn: " + "; ".join(s["label"] for s in g.sources) if g.sources else ""
