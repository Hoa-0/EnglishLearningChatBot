"""Thẻ ngữ pháp: ghép thông tin KC trong config/kc.yaml với phần bổ sung trong data/curated/grammar_cards.yaml.

kc.yaml là nguồn chuẩn của tên, quy tắc, nguyên nhân và ví dụ; grammar_cards.yaml chỉ thêm các ý quy tắc, cặp ví dụ,
từ khóa tìm kiếm, KC liên quan, nguồn và cờ `reviewed` (người dùng kiểm tay).
"""
from pathlib import Path

import yaml

from src.config import ROOT, load_edges, load_kcs

CARDS_PATH = ROOT / "data" / "curated" / "grammar_cards.yaml"
CRITERION_VI = {"cohesion": "Liên kết", "syntax": "Cấu trúc câu", "vocabulary": "Từ vựng",
                "phraseology": "Cụm từ", "grammar": "Ngữ pháp", "conventions": "Chính tả và dấu câu"}


def load_cards(kcs: list[dict], cards: dict, similar: list[tuple[str, str]]) -> list[dict]:
    """Một thẻ cho mỗi KC, theo thứ tự kc.yaml. Thiếu hoặc thừa KC trong `cards` → ValueError."""
    codes = [k["code"] for k in kcs]
    if set(cards) != set(codes):
        raise ValueError(f"grammar_cards.yaml lệch kc.yaml: thiếu {sorted(set(codes) - set(cards))}, "
                         f"thừa {sorted(set(cards) - set(codes))}")
    related = {c: [] for c in codes}
    for a, b in similar:
        related[a].append(b)
        related[b].append(a)
    out = []
    for k in kcs:
        extra = cards[k["code"]]
        ex = k.get("explain_example") or {}
        pairs = [{"wrong": k["example_wrong"], "right": k["example_right"], "explanation": None}]
        if ex:
            pairs.append({"wrong": ex["wrong"], "right": ex["right"], "explanation": ex["explanation"]})
        pairs += [{"wrong": p["wrong"], "right": p["right"], "explanation": p.get("explanation")}
                  for p in extra.get("pairs") or []]
        see = [c for c in dict.fromkeys([*(extra.get("see_also") or []), *related[k["code"]]]) if c != k["code"]]
        out.append({"id": f"grammar:{k['code']}", "kc": k["code"], "title": k["label_vi"], "name": k["name"],
                    "cefr": k["cefr"], "criterion": k["criterion"], "rule": k["rule"],
                    "points": list(extra.get("points") or []), "pairs": pairs, "cause_vi": k["cause_vi"],
                    "keywords_vi": list(extra.get("keywords_vi") or []),
                    "keywords_en": list(extra.get("keywords_en") or []), "see_also": see,
                    "sources": list(extra.get("sources") or []), "reviewed": bool(extra.get("reviewed"))})
    return out


def load_cards_from_config(path: Path = CARDS_PATH) -> list[dict]:
    cards = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    similar = [tuple(e) for e in load_edges().get("similar") or []]
    return load_cards(load_kcs(), cards, similar)


def card_search_text(card: dict) -> dict[str, str]:
    """Văn bản để đánh chỉ mục: `title` (tên + từ khóa, trọng số cao) và `body` (quy tắc, ý, nguyên nhân, ví dụ)."""
    title = " ".join([card["title"], card["name"], *card["keywords_vi"], *card["keywords_en"]])
    pairs = " ".join(f"{p['wrong']} {p['right']} {p.get('explanation') or ''}" for p in card["pairs"])
    body = " ".join([card["rule"], *card["points"], card["cause_vi"], pairs])
    return {"title": title, "body": body}


def render_preview(cards: list[dict]) -> str:
    """Markdown để người dùng kiểm tay: mỗi thẻ một mục, đúng nội dung sẽ hiện."""
    lines = ["# Thẻ ngữ pháp — bản xem trước để kiểm tay", "",
             "Sửa trong `data/curated/grammar_cards.yaml` (hoặc `config/kc.yaml` cho quy tắc, nguyên nhân, hai cặp "
             "ví dụ đầu), đặt `reviewed: true` cho thẻ đã kiểm, rồi chạy `python scripts/build_kb.py`.", ""]
    for c in cards:
        lines += [f"## {c['kc']} · {c['title']} ({c['cefr']}, {CRITERION_VI.get(c['criterion'], c['criterion'])})",
                  "", f"**Trạng thái:** {'đã kiểm' if c['reviewed'] else 'chưa kiểm (đang ẩn)'}", "",
                  f"**Quy tắc:** {c['rule']}", ""]
        lines += [f"- {p}" for p in c["points"]] + [""]
        for p in c["pairs"]:
            lines.append(f"- ✗ {p['wrong']}  →  ✓ {p['right']}" + (f"  — {p['explanation']}" if p["explanation"] else ""))
        lines += ["", f"**Vì sao người Việt hay sai:** {c['cause_vi']}", "",
                  f"**Từ khóa:** {', '.join(c['keywords_vi'])} | {', '.join(c['keywords_en'])}",
                  f"**Liên quan:** {', '.join(c['see_also']) or '—'}",
                  f"**Nguồn:** {'; '.join(c['sources'])}", ""]
    return "\n".join(lines)
