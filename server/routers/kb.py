"""Tra cứu kho tri thức: tìm kiếm chung, thẻ ngữ pháp (chỉ thẻ đã kiểm tay), từ vựng NGSL.

Thẻ chưa kiểm bị ẩn hoàn toàn: không có trong danh sách, chi tiết trả 404, không có trong kết quả tìm kiếm.
Nghĩa tiếng Việt do Qwen dịch mà chưa kiểm kèm nhãn `meaning_vi_label`.
"""
import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from server.analysis import practice_kcs
from server.deps import get_con, get_kb_index, get_settings
from src.kb.search import MACHINE_LABEL, Index
from src.kb.store import get_card, get_word, lemma_of, list_cards, list_words

router = APIRouter(prefix="/api/kb")
KINDS = {"grammar", "vocab"}
LEVELS = {"A1", "A2", "B1", "B2", "C1", "C2", "none"}


def _url(hit) -> str:
    return f"/grammar/{hit.kc}" if hit.kind == "grammar" else f"/vocab/{hit.id.split(':', 1)[1]}"


@router.get("/search")
def search(q: str = "", kind: str | None = None, kc: str | None = None, cefr: str | None = None,
           index: Index = Depends(get_kb_index), settings: dict = Depends(get_settings)):
    if kind is not None and kind not in KINDS:
        raise HTTPException(422, f"Loại không hợp lệ: {kind}.")
    hits = index.search(q, kinds={kind} if kind else None, kc=kc, cefr=cefr, k=settings["kb"]["search_k"])
    return {"hits": [{"id": x.id, "kind": x.kind, "title": x.title, "snippet": x.snippet, "kc": x.kc,
                      "cefr": x.cefr, "label": x.label, "url": _url(x)} for x in hits]}


@router.get("/grammar")
def grammar(con: sqlite3.Connection = Depends(get_con)):
    return {"cards": [{k: c[k] for k in ("kc", "title", "name", "cefr", "criterion", "rule")}
                      for c in list_cards(con)]}


@router.get("/grammar/{kc}")
def grammar_card(kc: str, con: sqlite3.Connection = Depends(get_con)):
    card = get_card(con, kc)
    if card is None:
        raise HTTPException(404, "Thẻ ngữ pháp này chưa sẵn sàng.")
    titles = {c["kc"]: c["title"] for c in list_cards(con, include_unreviewed=True)}
    reviewed = {c["kc"] for c in list_cards(con)}
    card["see_also"] = [{"kc": k, "title": titles.get(k, k), "available": k in reviewed} for k in card["see_also"]]
    card["practice_available"] = kc in practice_kcs(con)
    return card


@router.get("/vocab")
def vocab(cefr: str | None = None, page: int = 1, con: sqlite3.Connection = Depends(get_con),
          settings: dict = Depends(get_settings)):
    if cefr is not None and cefr not in LEVELS:
        raise HTTPException(422, f"Cấp không hợp lệ: {cefr}.")
    size = settings["kb"]["vocab_page_size"]
    words, total = list_words(con, cefr, max(page, 1), size)
    return {"words": [_entry(w) for w in words], "total": total, "page": max(page, 1), "size": size}


def _entry(w: dict) -> dict:
    machine = w["meaning_vi"] and w["meaning_vi_source"] == "qwen" and not w["meaning_vi_reviewed"]
    return {**w, "meaning_vi_label": MACHINE_LABEL if machine else None}


@router.get("/vocab/{word}")
def vocab_entry(word: str, con: sqlite3.Connection = Depends(get_con)):
    lemma = lemma_of(con, word)
    w = get_word(con, lemma) if lemma else None
    if w is None:
        raise HTTPException(404, "Không có từ này trong danh sách từ vựng.")
    return _entry(w)
