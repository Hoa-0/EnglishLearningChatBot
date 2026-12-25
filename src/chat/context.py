"""Ngữ cảnh cho chatbot (MR6). Mọi hàm chỉ ĐỌC: bài tập, câu trả lời đã nộp, chẩn đoán, mastery, đồ thị.

Ngữ cảnh bài tập là một dict (xem `exercise_context`); `context_text` đổi nó thành đoạn văn bản gửi cho Qwen.
`reveal=False` (dùng cho gợi ý trước khi trả lời) bỏ đáp án và mọi chỗ sửa khỏi ngữ cảnh.
"""
import difflib
import json
import random
import re
import sqlite3

from src.bank.focus import fill, has_focus, plain, split_focus
from src.config import load_kcs
from src.diagnosis.spans import apply_edits, split_sentences_with_offsets
from src.kc.graph import SkillGraph

TYPE_VI = {"choose": "Chọn câu viết đúng", "mcq4": "Chọn đáp án đúng", "fill": "Điền vào chỗ trống",
           "fix": "Sửa lại câu cho đúng", "order": "Sắp xếp các câu thành đoạn văn"}
FOCUS_VI = {"choose": "Chọn cách viết đúng cho phần in đậm", "fix": "Sửa phần in đậm cho đúng"}
CRIT_VI = {"cohesion": "Liên kết", "syntax": "Cấu trúc câu", "vocabulary": "Từ vựng",
           "phraseology": "Cụm từ", "grammar": "Ngữ pháp", "conventions": "Chính tả, dấu câu"}
OP_VI = {"M": "thiếu từ", "U": "thừa từ", "R": "dùng sai từ hoặc dạng từ"}


def kc_info() -> dict[str, dict]:
    return {k["code"]: k for k in load_kcs()}


# --- định dạng đáp án ----------------------------------------------------------------------
def format_key(ex: dict) -> str:
    key = ex["answer"]
    if ex["type"] == "order":
        return "\n".join(f"{i}. {s}" for i, s in enumerate(key, 1))
    if isinstance(key, list):
        return " / ".join(key)
    return str(key)


def format_answer(ex: dict, answer) -> str | None:
    """Câu trả lời đã nộp, đọc được (choose/mcq4 lưu chỉ số phương án)."""
    if answer is None:
        return None
    if ex["type"] in ("choose", "mcq4") and isinstance(answer, int) and ex.get("options"):
        return ex["options"][answer] if 0 <= answer < len(ex["options"]) else str(answer)
    if ex["type"] == "order" and isinstance(answer, list):
        return "\n".join(f"{i}. {s}" for i, s in enumerate(answer, 1))
    return str(answer)


def wrong_sentence(ex: dict) -> str | None:
    """Câu sai gốc của bài (fix: đề; choose: phương án không phải đáp án; bài phần in đậm: đề bỏ dấu in đậm);
    None với dạng khác."""
    if has_focus(ex):
        return plain(ex["prompt"])
    if ex["type"] == "fix":
        return ex["prompt"]
    if ex["type"] == "choose" and ex.get("options"):
        rest = [o for o in ex["options"] if o != ex["answer"]]
        return rest[0] if rest else None
    return None


def word_changes(wrong: str, right: str) -> list[tuple[str, str]]:
    """Các chỗ khác nhau giữa hai câu theo từ: [(cụm sai, cụm đúng)]; '' là thiếu/thừa."""
    a, b = wrong.split(), right.split()
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if tag != "equal":
            out.append((" ".join(a[i1:i2]), " ".join(b[j1:j2])))
    return out


def errant_op(ex: dict) -> str | None:
    """Loại lỗi gốc của bài sinh từ M2 (vd. 'R:VERB:TENSE'), None nếu bài giáo trình."""
    src = ex.get("source")
    src = json.loads(src) if isinstance(src, str) else (src or {})
    return src.get("errant")


# --- lý do planner chọn bài ------------------------------------------------------------------
def planner_reason(kc: str, agent: str, difficulty: float, mastery: float, goal_criteria: list[str],
                   goal_kcs: list[str], policy: str, kcs: dict | None = None, graph: SkillGraph | None = None,
                   detour_from: str | None = None) -> str:
    """Giải thích bằng lời vì sao planner giao bài này — dựng từ đúng các quy tắc của P/S/D-Agent."""
    kcs = kcs or kc_info()
    graph = graph or SkillGraph()
    name = f"{kc} {kcs[kc]['name']}"
    crit = kcs[kc]["criterion"]
    parts = []
    if agent == "S" and detour_from:
        parts.append(f"Bạn đang gặp khó ở {detour_from} {kcs[detour_from]['name']} (hai lần liên tiếp mức thành thạo "
                     f"gần như không tăng), nên S-Agent chèn bài của {name} — KC dễ nhầm với nó — để luyện so sánh.")
    elif crit in goal_criteria:
        why = "là KC cần luyện" if kc in goal_kcs else "thuộc tiêu chí mục tiêu"
        parts.append(f"{name} {why}: tiêu chí {CRIT_VI[crit]} của bài viết chẩn đoán được chọn làm mục tiêu.")
        if policy == "knowlp_g":
            parts.append("Planner chọn KC có lợi ích kỳ vọng lớn nhất cho điểm các tiêu chí mục tiêu: mức thành thạo "
                         f"càng thấp thì càng lợi (hiện {mastery:.2f}).")
    else:
        targets = [g for g in goal_kcs if kc in graph.prereqs(g) or kc in _ancestors(graph, g)]
        if targets:
            parts.append(f"{name} là kiến thức nền (tiên quyết) của "
                         + ", ".join(f"{g} {kcs[g]['name']}" for g in targets)
                         + "; nắm chắc nó trước giúp học KC mục tiêu hiệu quả hơn.")
        else:
            parts.append(f"{name} được chọn để củng cố thêm kỹ năng của bạn.")
    parts.append(f"D-Agent chọn bài có độ khó ({difficulty:.2f}) gần nhất với mức thành thạo hiện tại "
                 f"({mastery:.2f}) để bài không quá dễ cũng không quá khó.")
    return " ".join(parts)


def _ancestors(graph: SkillGraph, kc: str) -> set[str]:
    import networkx as nx
    return set(nx.ancestors(graph.prereq, kc))


# --- ví dụ cùng KC -------------------------------------------------------------------------
def example_for_kc(con: sqlite3.Connection, kc: str, exclude_id: int | None = None,
                   seed: str | int = 0) -> tuple[str, str] | None:
    """Một cặp (câu sai, câu đúng) khác cùng KC lấy từ kho bài sửa lỗi; None nếu KC không có bài dạng fix."""
    ids = [r[0] for r in con.execute("SELECT id FROM exercise WHERE kc = ? AND type = 'fix' AND id != ? "
                                     "AND owner_user_id IS NULL",           # không lộ câu trong bài viết người khác
                                     (kc, exclude_id or -1))]
    if not ids:
        return None
    row = con.execute("SELECT prompt, answer FROM exercise WHERE id = ?",
                      (random.Random(f"{seed}:{kc}").choice(ids),)).fetchone()
    return row[0], json.loads(row[1])


# --- ngữ cảnh bài tập ----------------------------------------------------------------------
def exercise_context(ex: dict, answer=None, correct: bool | None = None, reason: str | None = None,
                     example: tuple[str, str] | None = None, reveal: bool = True, kcs: dict | None = None,
                     point: dict | None = None) -> dict:
    """reveal=False: ngữ cảnh cho gợi ý trước khi trả lời — không có đáp án, câu trả lời, chỗ sửa.
    point: điểm ngữ pháp của bài (grammar_points.yaml); đã kiểm thì quy tắc hiện là quy tắc của điểm, hẹp hơn KC."""
    kcs = kcs or kc_info()
    k = kcs[ex["kc"]]
    ctx = {"kc": ex["kc"], "kc_name": k["name"], "rule": k.get("rule", ""), "hint": k.get("hint", ""),
           "description": k.get("description", ""), "type": ex["type"],
           "type_vi": FOCUS_VI[ex["type"]] if has_focus(ex) else TYPE_VI.get(ex["type"], ex["type"]),
           "prompt": ex["prompt"], "options": ex.get("options"), "reason": reason, "reveal": reveal,
           "key_values": _key_values(ex), "rule_label": f"{ex['kc']} {k['name']}"}
    if point and point.get("reviewed") and point.get("rule_vi"):
        ctx.update(rule=point["rule_vi"], rule_label=point["name_vi"])
    if reveal:
        wrong = wrong_sentence(ex)
        key = ex["answer"] if isinstance(ex["answer"], str) else None
        op = errant_op(ex)
        if has_focus(ex) and key is not None:             # đáp án chỉ là phần in đậm: chỗ sửa là chính phần đó
            changes, key_text = [(split_focus(ex["prompt"])[1], key)], f"{key} (cả câu: {fill(ex['prompt'], key)})"
        else:
            changes, key_text = word_changes(wrong, key) if wrong and key else [], format_key(ex)
        ctx.update(key_text=key_text, answer_text=format_answer(ex, answer), correct=correct,
                   wrong_sentence=wrong, changes=changes,
                   op_text=OP_VI.get(op.split(":")[0]) if op else None, etype=op, example=example)
    return ctx


def _key_values(ex: dict) -> list[str]:
    """Mọi chuỗi đáp án chấp nhận được (để kiểm tra gợi ý có lộ đáp án không)."""
    key = ex["answer"]
    if ex["type"] == "order":
        return [" ".join(key)]
    return [str(v) for v in key] if isinstance(key, list) else [str(key)]


def context_text(ctx: dict) -> str:
    """Ngữ cảnh bài tập dạng văn bản cho Qwen."""
    lines = [f"Kỹ năng (KC): {ctx['kc']} {ctx['kc_name']} — {ctx['description']}",
             f"Quy tắc: {ctx['rule']}", f"Dạng bài: {ctx['type_vi']}", f"Đề: {ctx['prompt']}"]
    if ctx.get("options"):
        lines.append("Phương án: " + " | ".join(ctx["options"]))
    if ctx["reveal"]:
        if ctx.get("answer_text") is not None:
            lines.append(f"Người học trả lời: {ctx['answer_text']}")
            lines.append("Kết quả: " + ("đúng" if ctx.get("correct") else "sai"))
        lines.append(f"Đáp án đúng: {ctx['key_text']}")
        if ctx.get("changes"):
            lines.append("Chỗ sửa trong câu: " + "; ".join(f"'{a or '∅'}' → '{b or '∅'}'" for a, b in ctx["changes"]))
        if ctx.get("op_text"):
            lines.append(f"Loại lỗi: {ctx['op_text']}")
    if ctx.get("reason"):
        lines.append(f"Vì sao planner giao bài này: {ctx['reason']}")
    return "\n".join(lines)


# --- ngữ cảnh bài viết ---------------------------------------------------------------------
def essay_context(essay: dict, scores: dict[str, float], mastery: dict[str, float], goal_criteria: list[str],
                  goal_kcs: list[str], diag: dict | None = None, next_reason: str | None = None,
                  second: dict | None = None, second_scores: dict[str, float] | None = None,
                  threshold: float = 3.0, kcs: dict | None = None) -> dict:
    kcs = kcs or kc_info()
    counts = (diag or {}).get("counts", {})
    edits = [e for e in (diag or {}).get("edits", []) if e.get("kc")]
    return {"text": essay["text"], "prompt": essay.get("prompt"), "scores": scores, "mastery": mastery,
            "goal_criteria": goal_criteria, "goal_kcs": goal_kcs, "counts": counts, "edits": edits,
            "has_diag": diag is not None, "next_reason": next_reason, "threshold": threshold, "kcs": kcs,
            "second_text": second["text"] if second else None, "second_scores": second_scores}


def essay_text(ctx: dict, max_edits: int = 15) -> str:
    kcs = ctx["kcs"]
    lines = [f"Đề: {ctx['prompt']}", f"Bài viết của người học:\n{ctx['text']}",
             "Điểm DeBERTa (1–5, sai số khoảng ±0,47): " + ", ".join(
                 f"{CRIT_VI[c]} {v:.2f}" for c, v in ctx["scores"].items()),
             "Tiêu chí mục tiêu: " + ", ".join(CRIT_VI[c] for c in ctx["goal_criteria"]),
             "KC cần luyện: " + (", ".join(f"{k} {kcs[k]['name']} ({ctx['mastery'][k]:.2f})"
                                          for k in ctx["goal_kcs"]) or "không có")]
    if ctx["edits"]:
        lines.append("Lỗi mô hình sửa câu tìm thấy: " + "; ".join(
            f"[{e['kc']} {kcs[e['kc']]['name']}] '{e['orig'] or '∅'}' → '{e['correction'] or '∅'}'"
            for e in ctx["edits"][:max_edits]))
    if ctx.get("next_reason"):
        lines.append(f"Bài tập kế tiếp trong lộ trình: {ctx['next_reason']}")
    if ctx.get("second_scores"):
        lines.append(f"Bài viết lại:\n{ctx['second_text']}")
        lines.append("Điểm bài viết lại: " + ", ".join(
            f"{CRIT_VI[c]} {v:.2f} ({v - ctx['scores'][c]:+.2f})" for c, v in ctx["second_scores"].items()))
    return "\n".join(lines)


def normalize(s: str) -> str:
    s = s.lower().replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", re.sub(r"[\"'.,!?;:()«»*`]", " ", s)).strip()


# --- một lỗi trong bài viết ----------------------------------------------------------------
def essay_edit_context(sentence: str, orig: str, correction: str, corrected_sentence: str, kc: str | None,
                       kcs: dict | None = None, etype: str | None = None) -> dict:
    """Ngữ cảnh giải thích một chỉnh sửa trên bài viết: câu gốc, chỗ sửa, câu đã sửa, quy tắc và nguyên nhân của KC
    (kc None: chỉnh sửa không thuộc kỹ năng nào — chỉ có chỗ sửa)."""
    k = (kcs or kc_info()).get(kc) if kc else None
    return {"sentence": sentence, "orig": orig, "correction": correction, "corrected_sentence": corrected_sentence,
            "kc": kc if k else None, "kc_name": k["name"] if k else None, "label": (k.get("label_vi") or k["name"]) if k else None,
            "rule": k.get("rule", "") if k else "", "cause": k.get("cause_vi", "") if k else "",
            "example": k.get("explain_example") if k else None, "etype": etype}


def edit_context(text: str, edit: dict, kcs: dict) -> dict:
    """Ngữ cảnh giải thích một chỉnh sửa đang hiển thị (vị trí ký tự trong bài gốc)."""
    sent, start = text, 0
    for s, s0, cmap in split_sentences_with_offsets(text):
        end = cmap[-1] + 1 if cmap else s0
        if s0 <= edit["char_start"] <= end:
            sent, start = text[s0:end], s0
            break
    local = {**edit, "char_start": edit["char_start"] - start, "char_end": edit["char_end"] - start}
    if not (0 <= local["char_start"] <= local["char_end"] <= len(sent)):
        sent, local = text, edit
    corrected = apply_edits(sent, [local], {0})
    return essay_edit_context(sent, edit["orig"], edit["correction"], corrected, edit.get("kc"), kcs, edit.get("type"))


def essay_edit_text(ctx: dict) -> str:
    lines = [f"Câu của người học: {ctx['sentence']}",
             f"Chỗ sửa: '{ctx['orig'] or '∅'}' → '{ctx['correction'] or '∅'}'",
             f"Câu sau khi sửa: {ctx['corrected_sentence']}"]
    if ctx["kc"]:
        lines += [f"Kỹ năng (KC): {ctx['kc']} {ctx['kc_name']}", f"Quy tắc: {ctx['rule']}",
                  f"Nguyên nhân thường gặp: {ctx['cause']}"]
    return "\n".join(lines)


# --- ngữ cảnh người học tổng hợp (trang /tutor) ---------------------------------------------
def learner_context(con: sqlite3.Connection, user_id: str, settings: dict, edits: list[dict] | None = None) -> dict:
    """Tóm tắt việc học của một người cho trò chuyện chung. `edits`: chỉnh sửa của bài viết có chẩn đoán mới nhất
    theo thứ tự hiển thị (server dựng bằng corrections_view; số thứ tự khớp màn hình). `answer_keys` chỉ để kiểm lộ
    đáp án, KHÔNG được đưa vào văn bản gửi mô hình."""
    from src.bkt.store import get_mastery
    from src.config import load_criteria
    from src.planner.session import PathSession
    from src.bkt.evidence import correct_counts
    from src.ui_labels import kc_level, score_label
    ui, kcs = settings["ui"], kc_info()
    row = con.execute("SELECT * FROM essay WHERE user_id = ? ORDER BY id DESC LIMIT 1", (user_id,)).fetchone()
    ctx = {"has_essay": row is not None, "scores": {}, "errors": [], "error_counts": {}, "mastery": {},
           "weakest": [], "stage": None, "pending": None, "answer_keys": []}
    if row is None:
        return ctx
    ctx["scores"] = {c: (row[c], score_label(row[c], ui)["label"]) for c in load_criteria() if row[c] is not None}
    max_edits = int(settings["chat"]["context_max_edits"])
    for i, e in enumerate(edits or [], 1):
        if e.get("kc"):
            ctx["error_counts"][e["kc"]] = ctx["error_counts"].get(e["kc"], 0) + 1
        if i <= max_edits:
            k = kcs.get(e.get("kc"))
            ctx["errors"].append({"n": i, "kc": e.get("kc"), "label": (k.get("label_vi") or k["name"]) if k else None,
                                  "orig": e["orig"], "correction": e["correction"]})
    mastery = get_mastery(con, user_id)
    correct = correct_counts(con, user_id)
    ctx["mastery"] = {kc: kc_level(p, correct.get(kc, 0), settings)["label"] for kc, p in mastery.items()}
    ctx["weakest"] = [(kc, kcs[kc].get("label_vi") or kcs[kc]["name"])
                      for kc, _ in sorted(mastery.items(), key=lambda t: t[1])[:5] if kc in kcs]
    s = PathSession.load(con, user_id, settings=settings)
    if s is not None and s.status == "active":
        cur = s.current()
        ctx["stage"] = {"step": s.step + 1, "k": s.k}
        if cur:
            ex = cur["exercise"]
            ctx["pending"] = {"kc": cur["kc"], "label": kcs[cur["kc"]].get("label_vi"), "type": ex["type"],
                              "prompt": ex["prompt"], "options": ex.get("options")}
            ctx["answer_keys"] = _key_values(ex)
    return ctx


def learner_context_text(ctx: dict, max_chars: int) -> str:
    if not ctx["has_essay"]:
        return "Người học chưa có bài viết nào; chưa có điểm, lỗi hay mức nắm vững."[:max_chars]
    lines = ["Điểm bài viết mới nhất: " + "; ".join(f"{c} {v:.1f} ({lab})" for c, (v, lab) in ctx["scores"].items())]
    if ctx["errors"]:
        lines.append("Lỗi trong bài viết mới nhất (số thứ tự như trên màn hình):")
        lines += [f"{e['n']}. {e['orig'] or '(thiếu)'} → {e['correction'] or '(bỏ)'}"
                  + (f" — {e['label']}" if e["label"] else "") for e in ctx["errors"]]
    if ctx["weakest"]:
        lines.append("Kỹ năng yếu nhất: " + ", ".join(f"{lab} ({ctx['mastery'].get(kc, '')})"
                                                       for kc, lab in ctx["weakest"]))
    if ctx["stage"]:
        lines.append(f"Đang ở bài {ctx['stage']['step']}/{ctx['stage']['k']} của chặng luyện tập.")
    if ctx["pending"]:
        p = ctx["pending"]
        opts = f" Phương án: {' | '.join(p['options'])}" if p.get("options") else ""
        lines.append(f"Bài đang chờ (chưa nộp, KHÔNG nêu đáp án): kỹ năng {p['label']}; đề: {p['prompt']}{opts}")
    return "\n".join(lines)[:max_chars]
