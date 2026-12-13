"""Sửa lỗi bài viết: chỉnh sửa có vị trí ký tự cho giao diện tô lỗi, quyết định chấp nhận / bỏ qua, bản đã sửa.

Bài chẩn đoán bằng phiên bản cũ lưu chỉnh sửa theo cách tách token cũ (không có vị trí ký tự, có chỉnh sửa giả). Lần đầu
đọc, `ensure_spans` dựng lại danh sách chỉnh sửa từ các câu Qwen đã sửa (diag["corrected"]) bằng ERRANT trên máy —
không cần máy phục vụ — và ghi lại một lần. Các trường đã dùng để khởi tạo mastery (counts, mastery, ...) giữ nguyên.
"""
import json
import sqlite3
from collections import Counter
from functools import lru_cache

from server.labels import card, kcs_by_code
from src.bank.m2 import build_connective_rule, build_errant_map
from src.config import load_kcs
from src.diagnosis.kc import rebuild_edits
from src.diagnosis.service import _annotator, kc_precision
from src.personal.errors import log_essay
from src.diagnosis.spans import GROUPS, OTHER_GROUP, apply_edits, group_of, severity

MODES = ("accepted", "errors", "all")


@lru_cache(maxsize=1)
def _errant_rules():
    kcs = load_kcs()
    return build_errant_map(kcs), build_connective_rule(kcs)


def _has_spans(diag: dict) -> bool:
    return all("char_start" in e for e in diag.get("edits", []))


def ensure_spans(con: sqlite3.Connection, essay_row, diag: dict | None) -> dict | None:
    """diag có vị trí ký tự (dựng lại và lưu nếu là bài cũ); None nếu không có chẩn đoán hoặc không dựng được."""
    if not diag:
        return None
    if _has_spans(diag):
        return diag
    emap, rule = _errant_rules()
    edits = rebuild_edits(essay_row["text"], diag, _annotator(), emap, rule)
    if edits is None:
        return None
    new = {**diag, "edits": edits, "counts_display": dict(Counter(e["kc"] for e in edits if e["kc"])),
           "edits_rebuilt": True}
    with con:
        con.execute("UPDATE essay_diag SET data = ? WHERE essay_id = ?",
                    (json.dumps(new, ensure_ascii=False), essay_row["id"]))
        log_essay(con, essay_row["user_id"], essay_row["id"], essay_row["text"], new)   # sổ lỗi theo chỉ số mới
    return new


def load_decisions(con: sqlite3.Connection, essay_id: int) -> dict[int, str]:
    return dict(con.execute("SELECT edit_index, decision FROM edit_decision WHERE essay_id = ?", (essay_id,)))


def _aligned(text: str, e: dict) -> bool:
    """Không bao giờ tô lệch: chỉ hiện chỉnh sửa có đoạn tô đúng bằng chữ gốc đã lưu."""
    return 0 <= e["char_start"] <= e["char_end"] <= len(text) and text[e["char_start"]:e["char_end"]] == e["orig"]


def _utf16(text: str, i: int) -> int:
    """Vị trí theo đơn vị UTF-16 (cách JavaScript đếm chuỗi): emoji và ký tự ngoài BMP chiếm 2 đơn vị."""
    return len(text[:i].encode("utf-16-le")) // 2


def corrections_view(con: sqlite3.Connection, essay_row, diag: dict | None, settings: dict) -> dict | None:
    diag = ensure_spans(con, essay_row, diag)
    if diag is None:
        return None
    ui, text = settings["ui"], essay_row["text"]
    prec, min_p = kc_precision(settings), settings["diagnosis"]["min_precision"]
    kcs = kcs_by_code()
    decisions = load_decisions(con, essay_row["id"])
    edits = []
    for i, e in enumerate(diag.get("edits", [])):
        if not _aligned(text, e):
            continue
        kc = e.get("kc") if e.get("kc") in kcs else None
        crit = kcs[kc]["criterion"] if kc else None
        edits.append({"index": i, "char_start": e["char_start"], "char_end": e["char_end"], "orig": e["orig"],
                      "js_start": _utf16(text, e["char_start"]), "js_end": _utf16(text, e["char_end"]),
                      "correction": e["correction"], "kc": kc, "type": e.get("type"),
                      "label": card(kc, None, ui)["label"] if kc else OTHER_GROUP["label"],
                      "criterion": crit, "group": group_of(crit), "severity": severity(kc, prec, min_p),
                      "precision": prec.get(kc) if kc else None, "decision": decisions.get(i)})
    n_err = sum(e["severity"] == "error" for e in edits)
    return {"edits": edits, "groups": [{"key": g["key"], "label": g["label"]} for g in GROUPS + [OTHER_GROUP]],
            "summary": {"errors": n_err, "suggestions": len(edits) - n_err,
                        "decided": sum(e["decision"] is not None for e in edits)}}


def save_decisions(con: sqlite3.Connection, essay_id: int, items: list[tuple[int, str | None]], source: str) -> None:
    """Ghi quyết định (None = xóa). source="bulk" không ghi đè quyết định đã có (thao tác hàng loạt)."""
    with con:
        for idx, decision in items:
            if decision is None:
                con.execute("DELETE FROM edit_decision WHERE essay_id = ? AND edit_index = ?", (essay_id, idx))
            elif source == "bulk":
                con.execute("INSERT OR IGNORE INTO edit_decision(essay_id, edit_index, decision, source) "
                            "VALUES (?,?,?,?)", (essay_id, idx, decision, source))
            else:
                con.execute("INSERT INTO edit_decision(essay_id, edit_index, decision, source) VALUES (?,?,?,?) "
                            "ON CONFLICT(essay_id, edit_index) DO UPDATE SET decision = excluded.decision, "
                            "source = excluded.source, decided_at = datetime('now')",
                            (essay_id, idx, decision, source))


def reset_decisions(con: sqlite3.Connection, essay_id: int) -> None:
    with con:
        con.execute("DELETE FROM edit_decision WHERE essay_id = ?", (essay_id,))


def corrected_text(text: str, view: dict, decisions: dict[int, str], mode: str = "accepted") -> str:
    """Bản đã sửa: chỉ chỉnh sửa đã chấp nhận / mọi lỗi (không gồm gợi ý) / mọi chỉnh sửa đang hiển thị."""
    shown = view["edits"]
    if mode == "accepted":
        pick = {e["index"] for e in shown if decisions.get(e["index"]) == "accept"}
    elif mode == "errors":
        pick = {e["index"] for e in shown if e["severity"] == "error"}
    else:
        pick = {e["index"] for e in shown}
    by_index = {e["index"]: e for e in shown}
    order = sorted(pick)
    return apply_edits(text, [by_index[i] for i in order], set(range(len(order))))
