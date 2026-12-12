"""Khối `analysis` của trang kết quả bài viết: ước lượng CEFR, mô tả chất lượng theo tiêu chí, điểm mạnh / yếu,
số thống kê, tóm tắt lỗi; và ngữ cảnh để giải thích một lỗi. Chỉ đọc."""
import sqlite3
from pathlib import Path

from src.analysis.cefr import MODEL_PATH, CefrModel
from src.analysis.report import error_summary, essay_stats, strengths_weaknesses
from src.chat.context import essay_edit_context
from src.config import load_analysis
from src.diagnosis.spans import apply_edits, split_sentences_with_offsets
from src.ui_labels import score_label

CEFR_PATH: Path = MODEL_PATH
_CACHE: dict[tuple, CefrModel | None] = {}


def cefr_model() -> CefrModel | None:
    """Mô hình CEFR (đọc lại khi file đổi); None nếu chưa huấn luyện."""
    p = Path(CEFR_PATH)
    try:
        key = (str(p), p.stat().st_mtime_ns)
    except FileNotFoundError:
        return None
    if key not in _CACHE:
        _CACHE.clear()
        _CACHE[key] = CefrModel.load(p)
    return _CACHE[key]


def practice_kcs(con: sqlite3.Connection) -> set[str]:
    """KC có bài trong kho (nút Luyện thêm chỉ hiện với các KC này)."""
    return {r[0] for r in con.execute("SELECT DISTINCT kc FROM exercise")}


def analysis_block(text: str, scores: dict, goal_criteria: list[str], corrections: dict | None,
                   settings: dict) -> tuple[dict, dict | None]:
    """(analysis, tech_cefr)."""
    ui, cfg = settings["ui"], settings["analysis"]
    stats = essay_stats(text, cfg["mattr_window"])
    texts = load_analysis()["levels"]
    levels = {c: texts[c][score_label(v, ui)["level"]] for c, v in scores.items()}
    sw = strengths_weaknesses(scores, ui, settings["goals"]["score_threshold"], goal_criteria)
    errors = error_summary(corrections["edits"], stats["words"]) if corrections else None
    model = cefr_model()
    cefr = tech = cefr_test = None
    if model is not None:
        est = model.estimate(scores, text, cfg["cefr_interval_mass"])
        cefr = {k: est[k] for k in ("label", "low", "high")}
        if model.test:
            cefr_test = {"within_interval": model.test["within_interval"], "n": model.test["n"]}
        tech = {"probs": est["probs"], "model": model.version, "test": model.test}
    return ({"stats": stats, "levels": levels, **sw, "errors": errors, "cefr": cefr, "cefr_test": cefr_test},
            tech)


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
    return essay_edit_context(sent, edit["orig"], edit["correction"], corrected, edit.get("kc"), kcs)
