"""Dựng kết quả một bài viết (EssayResult) cho giao diện: điểm thành lời, lỗi theo câu, kỹ năng mục tiêu, so sánh
với bài đầu chặng (bài kiểm tra), và khối `tech` cho chế độ chi tiết kỹ thuật."""
import sqlite3

from server.analysis import analysis_block, practice_kcs
from server.corrections import corrections_view
from server.labels import CRIT_VI, card, kc_card, kcs_by_code
from src import journey
from src.bank.textbook import split_sentences
from src.bkt.evidence import correct_counts
from src.bkt.store import get_mastery, load_diag
from src.config import load_criteria
from src.kb.store import lemma_of, reviewed_kcs
from src.personal import profile
from src.planner.goals import select_goals
from src.ui_labels import score_label


def essay_kind(row) -> str:
    if row["path_id"] is not None:
        return "checkpoint"
    return "diagnostic" if row["round"] == 1 else "rewrite_legacy"


def scores_of(row) -> dict[str, float]:
    return {c: row[c] for c in load_criteria()}


def summary_text(scores: dict[str, float], goal_criteria: list[str], threshold: float) -> str:
    """Một câu tóm tắt: "Một chỗ cần luyện: Ngữ pháp." / "2 chỗ cần luyện: Ngữ pháp và Liên kết."."""
    names = [CRIT_VI[c] for c in goal_criteria]
    joined = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " và " + names[-1]
    if any(scores[c] < threshold for c in goal_criteria):
        n = "Một chỗ" if len(names) == 1 else f"{len(names)} chỗ"
        return f"{n} cần luyện: {joined}."
    return f"Bài viết khá đều tay. Nên luyện thêm: {joined}."


def sentences_view(text: str, diag: dict | None, ui: dict) -> list[dict] | None:
    """Câu của bài (cách tách giống bộ chẩn đoán) kèm các chỉnh sửa thuộc một kỹ năng; None khi không có chẩn đoán."""
    if not diag:
        return None
    kcs = kcs_by_code()
    sents = [{"text": s, "edits": []} for s in split_sentences(text)]
    for e in diag.get("edits", []):
        if e.get("kc") in kcs and 0 <= e["sentence"] < len(sents):
            sents[e["sentence"]]["edits"].append(
                {"orig": e["orig"], "correction": e["correction"], "kc": e["kc"],
                 "label": card(e["kc"], None, ui)["label"], "criterion": kcs[e["kc"]]["criterion"],
                 "type": e["type"]})
    return sents


def essay_result(con: sqlite3.Connection, row, settings: dict, serve_error: str | None = None) -> dict:
    ui, threshold = settings["ui"], settings["goals"]["score_threshold"]
    scores = scores_of(row)
    mastery, correct = get_mastery(con, row["user_id"]), correct_counts(con, row["user_id"])
    goal_crit, goal_kcs = select_goals(scores, mastery, settings=settings, correct=correct) if mastery else ([], [])
    diag = load_diag(con, row["id"])
    corrections = corrections_view(con, row, diag, settings)
    practice = practice_kcs(con)          # nút Luyện thêm chỉ hiện với KC có bài trong kho (không thì POST /drills 409)
    if corrections:
        kcs, cards = kcs_by_code(), reviewed_kcs(con)
        for e in corrections["edits"]:
            e["cause"] = kcs[e["kc"]].get("cause_vi") if e["kc"] else None
            e["practice_available"] = bool(e["kc"]) and e["kc"] in practice
            e["grammar_card"] = bool(e["kc"]) and e["kc"] in cards
            e["vocab_word"] = lemma_of(con, e["correction"]) if e["kc"] == "K7" else None
    analysis, tech_cefr = analysis_block(row["text"], scores, goal_crit, corrections, settings)
    if analysis["errors"]:
        for t in analysis["errors"]["top_kcs"]:
            t["practice_available"] = t["kc"] in practice
    diag = load_diag(con, row["id"])                     # có thể vừa được dựng lại chỉnh sửa (bài cũ)
    counts = (diag or {}).get("counts_display") or (diag or {}).get("counts", {})
    compare = None
    kind = essay_kind(row)
    if kind == "checkpoint":
        prog = journey.stage_progress(con, row["path_id"])
        stage = next(s for s in journey.stages(con, row["user_id"], settings=settings) if s["path_id"] == row["path_id"])
        compare = {"previous_essay_id": stage["start_essay_id"], "before": prog["before"], "after": prog["after"],
                   "e_p": prog["e_p"], "goal_criteria": stage["goal_criteria"], "stage_index": stage["index"]}
    tech_diag = None
    if diag:
        tech_diag = {k: diag.get(k) for k in ("adjusted", "counts", "mastery_deberta", "mastery", "precision",
                                              "n_words", "seconds")}
        tech_diag["alpha"] = settings["diagnosis"]["alpha"]
        tech_diag["min_precision"] = settings["diagnosis"]["min_precision"]
        tech_diag["edits_rebuilt"] = bool(diag.get("edits_rebuilt"))
    return {"id": row["id"], "kind": kind, "round": row["round"], "prompt": row["prompt"], "text": row["text"],
            "word_count": row["word_count"], "created_at": row["created_at"],
            "scores": {c: {"value": v, **score_label(v, ui)} for c, v in scores.items()},
            "summary": summary_text(scores, goal_crit, threshold) if goal_crit else "",
            "goal_criteria": goal_crit,
            "goal_kcs": [{**kc_card(k, mastery.get(k), correct.get(k, 0), settings), "errors": int(counts.get(k, 0)),
                          "practice_available": k in practice} for k in goal_kcs],
            "sentences": sentences_view(row["text"], diag, ui), "corrections": corrections,
            "compare": compare, "serve_error": serve_error, "analysis": analysis,
            "placement_invite": kind == "diagnostic" and profile.placement_state(con, row["user_id"]) == "none",
            "tech": {"scores_raw": scores, "threshold": threshold, "error_margin": ui["error_margin"],
                     "diag": tech_diag, "cefr": tech_cefr}}
