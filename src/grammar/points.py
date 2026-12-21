"""Điểm ngữ pháp: nạp định nghĩa từ YAML (grammar_points.points_file)."""
from functools import lru_cache
from pathlib import Path

import yaml

from src.config import ROOT, load_settings


def _cfg() -> dict:
    return load_settings()["grammar_points"]


def grammar_kcs() -> list[str]:
    return list(_cfg()["kcs"])


@lru_cache(maxsize=4)
def _load(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        d = yaml.safe_load(f)
    pts = [{**p, "examples": p.get("examples") or [], "textbook_sections": p.get("textbook_sections") or [],
            "reviewed": bool(p.get("reviewed"))} for p in d["points"]]
    return {"points": pts, "uncountable": sorted({w.lower() for w in d.get("uncountable") or []})}


def load_points(path: str | Path | None = None) -> dict:
    return _load(str(Path(path) if path else ROOT / _cfg()["points_file"]))


def points_by_id() -> dict[str, dict]:
    return {p["id"]: p for p in load_points()["points"]}


def points_of(kc: str) -> list[dict]:
    return [p for p in load_points()["points"] if p["kc"] == kc]


# --- phân loại bài vào điểm ---------------------------------------------------------------------------------------
# Bài ERRANT chỉ có đúng một lỗi: so token câu sai với câu đúng để lấy phần bị sửa, rồi áp luật của KC
# (phần bị sửa + mã ERRANT + nhãn spaCy trên câu đúng khi cần). Không gán được → "<kc>_other".
import difflib  # noqa: E402
import json  # noqa: E402
import string  # noqa: E402

_PUNCT = string.punctuation + "“”‘’«»…—–"
_BE = {"is", "are", "was", "were", "am", "be", "been", "being", "'s", "'re", "'m"}
_HAVE = {"have", "has", "'ve"}
_MODAL = {"will", "would", "can", "could", "shall", "should", "'ll", "wo", "ca"}
_OTHER_DET = {"my", "your", "his", "her", "its", "our", "their", "this", "that", "these", "those", "some", "any",
              "each", "every", "no", "much", "many", "another", "other", "all", "both", "either", "neither"}
_WH = {"what", "where", "when", "why", "how", "who", "which", "whether", "if", "whom", "whose"}
_AUX = {"is", "are", "was", "were", "do", "does", "did", "can", "could", "will", "would", "has", "have", "had",
        "should", "shall", "may", "might", "must", "am"}
_REL = {"who", "which", "that", "whose", "whom"}
_PARTICLES = {"up", "out", "off", "on", "down", "in", "away", "back", "over", "around", "round", "about", "through",
              "along", "across", "by", "forward", "ahead", "apart", "into", "onto", "after", "together"}
_IN_ON_AT = {"in", "on", "at"}
_COMPARE = {"more", "most", "less", "least", "better", "best", "worse", "worst", "further", "furthest", "farther",
            "farthest", "fewer"}
_NLP = None


def _nlp():
    global _NLP
    if _NLP is None:
        import spacy
        _NLP = spacy.load("en_core_web_sm")
    return _NLP


_DOCS: dict[str, object] = {}


def _doc(text: str):
    d = _DOCS.get(text)
    if d is None:
        if len(_DOCS) > 20000:
            _DOCS.clear()
        d = _DOCS[text] = _nlp()(text)
    return d


def warm(texts: list[str], batch: int = 500) -> None:
    """Chạy spaCy theo lô cho các câu sẽ cần nhãn (nhanh hơn gọi từng câu)."""
    todo = [t for t in dict.fromkeys(texts) if t not in _DOCS]
    for t, d in zip(todo, _nlp().pipe(todo, batch_size=batch)):
        _DOCS[t] = d


def _norm(tok: str) -> str:
    return tok.strip(_PUNCT).casefold()


def _span(wrong: str, right: str) -> dict | None:
    w_raw, r_raw = wrong.split(), right.split()
    w, r = [_norm(t) for t in w_raw], [_norm(t) for t in r_raw]
    ops = [o for o in difflib.SequenceMatcher(a=w, b=r, autojunk=False).get_opcodes() if o[0] != "equal"]
    if not ops:
        return None
    _, i1, i2, j1, j2 = ops[0]
    return {"orig": [t for t in w[i1:i2] if t], "cor": [t for t in r[j1:j2] if t], "start": j1, "end": j2,
            "orig_raw": w_raw[i1:i2], "cor_raw": r_raw[j1:j2], "wrong": w, "right": r, "right_raw": r_raw}


def edit_span(wrong: str, right: str) -> dict | None:
    s = _span(wrong, right)
    return None if s is None else {k: s[k] for k in ("orig", "cor", "start", "end")}


def _text(v) -> str:
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except (ValueError, TypeError):
            return v
    return v[0] if isinstance(v, list) and v else v


def wrong_sentence(ex: dict) -> str | None:
    if ex["type"] == "fix":
        return ex["prompt"]
    if ex["type"] == "choose":
        right = _text(ex["answer"])
        others = [o for o in (ex.get("options") or []) if o != right]
        return others[0] if others else None
    return None


def _tags(right_raw: list[str], lo: int, hi: int) -> list:
    """Token spaCy của câu đúng nằm trong các token (tách theo khoảng trắng) lo..hi-1."""
    text, pos = " ".join(right_raw), []
    off = 0
    for t in right_raw:
        pos.append((off, off + len(t)))
        off += len(t) + 1
    lo, hi = max(lo, 0), min(hi, len(right_raw))
    if lo >= hi:
        return []
    a, b = pos[lo][0], pos[hi - 1][1]
    return [t for t in _doc(text) if t.idx < b and t.idx + len(t.text) > a]


_PRESENT_BE = {"is", "are", "am", "'s", "'re", "'m"}
_PAST_BE = {"was", "were"}


def _k3(s) -> str | None:
    words = set(s["orig"]) | set(s["cor"])
    if words & _MODAL:
        return "tense_future_modal"
    o, c = s["orig"], s["cor"]
    after = s["right"][s["end"]] if s["end"] < len(s["right"]) else ""
    if c and set(c) <= _HAVE | {"had"} and after == "to":          # have to / had to: không phải thì hoàn thành
        return "tense_past_simple" if "had" in c else "tense_present_simple"
    if o and c and len(c) == 1 and c[0] in _PRESENT_BE | _PAST_BE and set(o) <= _BE | _HAVE | {"had"}:
        # chỉ đổi dạng của be (were lost → are lost, is going → was going, has been → was): lỗi thì, không phải
        # lỗi bị động/tiếp diễn
        return "tense_past_simple" if c[0] in _PAST_BE else "tense_present_simple"
    seg = s["right"][max(0, s["start"] - 2): s["end"] + 1]
    toks = _tags(s["right_raw"], s["start"] - 1, max(s["end"], s["start"] + 1) + 1)
    tags = [t.tag_ for t in toks]
    if "had" in seg and any(t.lower_ == "had" and (t.dep_ == "aux" or t.dep_ == "auxpass") for t in toks):
        return "tense_past_perfect"                 # "had" là trợ động từ (had + V3), không phải động từ chính
    if set(s["cor"]) & _HAVE or (set(seg) & _HAVE and "VBN" in tags):
        return "tense_present_perfect"
    if set(seg) & _BE and "VBG" in tags:
        return "tense_continuous"
    if set(seg) & _BE and "VBN" in tags:
        return "tense_passive"
    core = [t.tag_ for t in _tags(s["right_raw"], s["start"], max(s["end"], s["start"] + 1))]
    if "VBD" in core or ("VBD" in tags and not s["cor"]):
        return "tense_past_simple"
    if {"VBZ", "VBP"} & set(core):
        return "tense_present_simple"
    return None


def _k5(s) -> str | None:
    o, c = set(s["orig"]), set(s["cor"])
    both = o | c
    if both and both <= {"the"}:
        return "art_the"
    if both and both <= {"a", "an"}:
        return "art_a_an"
    if o & {"a", "an", "the"} and c & {"a", "an", "the"} and both <= {"a", "an", "the"}:
        return "art_a_vs_the"
    if both & _OTHER_DET:
        return "art_other_det"
    return None


def _adj_adv(o: str, c: str) -> bool:
    pairs = {(o, c), (c, o)}
    return {o, c} == {"good", "well"} or any(
        y == x + "ly" or (x.endswith("y") and y == x[:-1] + "ily") or (x.endswith("le") and y == x[:-1] + "y")
        or (x.endswith("ic") and y == x + "ally") for x, y in pairs)


def _k6(s, errant: str) -> str | None:
    raw = s["orig_raw"] + s["cor_raw"]
    if "NOUN:POSS" in errant or any(t.rstrip(_PUNCT.replace("'", "")).endswith(("'s", "s'", "’s", "s’")) for t in raw):
        return "form_possessive"
    words = set(s["orig"]) | set(s["cor"])
    # ERRANT ADJ:FORM gồm cả cặp -ing/-ed (exciting/excited): chỉ tính là so sánh khi có dấu hiệu so sánh thật
    if words & _COMPARE or ("ADJ:FORM" in errant and any(w.endswith(("er", "est")) and len(w) > 4 for w in words)):
        return "form_comparison"
    if len(s["orig"]) == 1 and len(s["cor"]) == 1 and _adj_adv(s["orig"][0], s["cor"][0]):
        return "form_adj_adv"
    return "form_word_class"


_TIME_PLACE = {"morning", "afternoon", "evening", "night", "weekend", "weekends", "time", "moment", "end", "beginning",
               "home", "school", "work", "station", "airport", "street", "road", "city", "town", "country", "village",
               "university", "hospital", "office", "corner", "bus", "train", "beach", "park", "shop", "restaurant",
               "party", "meeting", "class", "front", "middle", "top", "bottom", "centre", "center", "world", "area",
               "o'clock", "christmas", "birthday", "holiday", "holidays", "summer", "winter", "spring", "autumn",
               "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "january", "february",
               "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"}


def _time_place(prep) -> bool:
    for c in prep.children:
        if c.dep_ in ("pobj", "pcomp"):
            if (c.ent_type_ in ("DATE", "TIME", "GPE", "LOC", "FAC") or c.like_num or c.lower_ in _TIME_PLACE
                    or c.pos_ == "PROPN"):
                return True
    return False


_NOT_COLLOC = {"than", "as", "like", "that"}       # so sánh / liên từ: không phải giới từ đi kèm cố định


def _attached(head, prep) -> bool:
    """Giới từ đứng ngay sau từ chính, hoặc chỉ cách một trạng từ / tiểu từ / đại từ (looking forward to,
    thank you for): dấu hiệu giới từ do từ chính chọn, không phải trạng ngữ (by asking, during my stay)."""
    gap = [t for t in head.doc[head.i + 1: prep.i]]
    return prep.i > head.i and len(gap) <= 1 and all(t.pos_ in ("ADV", "PART", "PRON") for t in gap)


# Đại từ (everyone, everything) không chọn giới từ cố định: giới từ sau nó là in/on/at chỉ nơi chốn hoặc "khác".
_HEAD = {"VERB": "prep_after_verb", "AUX": "prep_after_verb", "ADJ": "prep_after_adj", "NOUN": "prep_after_noun",
         "PROPN": "prep_after_noun"}


def _tp_word(tok) -> bool:
    return tok.ent_type_ in ("DATE", "TIME", "GPE", "LOC", "FAC") or tok.like_num or tok.lower_ in _TIME_PLACE


def _k8(s) -> str | None:
    o, c = set(s["orig"]), set(s["cor"])
    if (o | c) <= _NOT_COLLOC:
        return None                                   # "that" liên từ, than/as/like so sánh: không phải giới từ cố định
    swap = bool(o) and bool(c) and (o | c) <= _IN_ON_AT
    one_side = (not o or not c) and bool(o | c) and (o | c) <= _IN_ON_AT
    if s["cor"]:
        toks = _tags(s["right_raw"], s["start"], s["start"] + 1)
        prep = toks[0] if toks else None
        head = prep.head if prep is not None else None
        tp = prep is not None and _time_place(prep)
        attached = prep is not None and head is not None and _attached(head, prep)
    else:                                             # bỏ giới từ thừa: xét từ đứng trước và từ đứng sau chỗ bỏ
        before = _tags(s["right_raw"], s["start"] - 1, s["start"])
        after = _tags(s["right_raw"], s["start"], s["start"] + 1)
        prep, head = None, (before[-1] if before else None)
        tp = bool(after) and _tp_word(after[0])
        if after and after[0].lower_ == "to":
            return None                               # bỏ giới từ trước to V (for to see): không phải giới từ cố định
        attached = True                               # từ đứng ngay trước chỗ bỏ
    if (swap or one_side) and tp:
        return "prep_in_on_at"
    if head is not None and attached:
        if head.pos_ == "ADJ" and head.tag_ in ("JJR", "JJS"):
            return None                               # most of, more … than: lượng từ / so sánh
        if head.pos_ in _HEAD:
            return _HEAD[head.pos_]
    if swap or one_side:
        return "prep_in_on_at"
    return None


def _wh_aux(ws: list[str]) -> int:
    return sum(1 for a, b in zip(ws, ws[1:]) if a in _WH and b in _AUX)


def _k9(s, errant: str) -> str | None:
    if _wh_aux(s["wrong"]) > _wh_aux(s["right"]):
        return "wo_indirect_question"
    moved = set(s["orig"]) | set(s["cor"])
    if s["right_raw"] and s["right_raw"][-1].endswith("?") and moved & (_AUX | _MODAL):
        return None                                   # đảo trợ động từ trong câu hỏi trực tiếp: không có điểm riêng
    return "wo_position" if "WO" in errant else None


def _k10(s, errant: str) -> str | None:
    words = set(s["orig"]) | set(s["cor"])
    if "VERB:FORM" in errant or "PART" in errant:     # PART: "to" trước động từ, gán lại từ KC cụm động từ
        # chỉ khi có V-ing hoặc to; turn → turned sau has là phân từ, không phải to V / V-ing
        return "vform_to_ing" if "to" in words or any(w.endswith("ing") for w in words) else None
    if words & (_REL - {"that"}):
        return "pron_relative"
    if "that" in s["cor"]:
        toks = _tags(s["right_raw"], s["start"], s["end"])
        if any(t.lower_ == "that" and t.tag_ == "WDT" for t in toks):
            return "pron_relative"
    if "PRON" in errant:
        return "pron_personal"
    if "if" in s["right"] and set(s["right"]) & {"would", "will"}:
        return "clause_conditional"
    return None


def _singular(w: str) -> str:
    return w[:-2] if w.endswith("es") and w[:-2] in _uncountable() else w[:-1] if w.endswith("s") else w


def _uncountable() -> set[str]:
    return set(load_points()["uncountable"])


def _k13(s) -> str | None:
    words = set(s["orig"]) | set(s["cor"])
    if any(w in _uncountable() or _singular(w) in _uncountable() for w in words):
        return "num_uncountable"
    return "num_countable"


def classify(ex: dict, nlp=None) -> str | None:
    """Id điểm ngữ pháp của bài, hoặc "<kc>_other"; KC không thuộc 9 KC ngữ pháp → None."""
    global _NLP
    if nlp is not None:
        _NLP = nlp
    kc = ex["kc"]
    if kc not in grammar_kcs():
        return None
    src = ex.get("source") or {}
    if isinstance(src, str):
        src = json.loads(src or "{}")
    section = (src.get("section") or src.get("title") or "").casefold()
    if section:
        for p in points_of(kc):
            if any(t.casefold() in section for t in p["textbook_sections"]):
                return p["id"]
    if kc == "K14":
        w, r = wrong_sentence(ex), _text(ex["answer"])
        sp = _span(w, r) if w and isinstance(r, str) else None
        if sp is not None and not ((set(sp["orig"]) | set(sp["cor"])) & _PARTICLES):
            return f"{kc}_other"                      # for renew → to renew: không có tiểu từ nào bị sửa
        return "phrasal_particle"
    wrong, right = wrong_sentence(ex), _text(ex["answer"])
    s = _span(wrong, right) if wrong and isinstance(right, str) else None
    if s is None:
        return f"{kc}_other"
    errant = src.get("errant") or ""
    if kc == "K3":
        got = _k3(s)
    elif kc == "K4":
        got = "sva_be" if (set(s["orig"]) | set(s["cor"])) & _BE else "sva_verb_s"
    elif kc == "K5":
        got = _k5(s)
    elif kc == "K6":
        got = _k6(s, errant)
    elif kc == "K8":
        got = _k8(s)
    elif kc == "K9":
        got = _k9(s, errant)
    elif kc == "K10":
        got = _k10(s, errant)
    elif kc == "K13":
        got = _k13(s)
    else:
        got = None
    return got or f"{kc}_other"
