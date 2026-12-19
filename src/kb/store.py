"""Đọc/ghi bảng kho tri thức (`kb_item`, `vocab`).

`write_kb` ghi đè toàn bộ hai bảng trong một giao dịch, không đụng bảng khác. Thẻ ngữ pháp chưa kiểm
(`reviewed = 0`) bị ẩn: các hàm đọc mặc định bỏ qua, trừ khi `include_unreviewed=True` (đánh giá truy xuất).
"""
import csv
import json
import re
import sqlite3
import time
from pathlib import Path

NGSL_SOURCE = "NGSL 1.2 (Browne, Culligan, Phillips); cấp: CEFR-J Vocabulary Profile 1.5 / Octanove C1–C2"
NGSL_LICENSE = "CC BY-SA 4.0 (NGSL, Octanove); CEFR-J: miễn phí, ghi nguồn"
OSE_SOURCE = "OneStopEnglish (Vajjala & Lučić 2018)"
OSE_LICENSE = "CC BY-SA 4.0"
GRAMMAR_LICENSE = "Nội dung tự soạn; ví dụ và quy tắc tham khảo nguồn ghi trong thẻ"
_CARD_KEYS = ("id", "title", "cefr", "kc")


def write_kb(con: sqlite3.Connection, cards: list[dict], vocab: list[dict], readings: list[dict],
             vi: dict[str, dict]) -> dict[str, int]:
    with con:
        con.execute("DELETE FROM kb_item")
        con.execute("DELETE FROM vocab")
        con.executemany(
            "INSERT INTO kb_item(id,kind,title,body,cefr,kc,source,license,machine_generated,reviewed) "
            "VALUES (?,?,?,?,?,?,?,?,0,?)",
            [(c["id"], "grammar", c["title"], json.dumps({k: v for k, v in c.items() if k not in _CARD_KEYS},
                                                         ensure_ascii=False),
              c["cefr"], c["kc"], "; ".join(c["sources"]), GRAMMAR_LICENSE, int(c["reviewed"])) for c in cards])
        con.executemany(
            "INSERT INTO kb_item(id,kind,title,body,cefr,kc,source,license,machine_generated,reviewed) "
            "VALUES (?,?,?,?,?,NULL,?,?,0,1)",
            [(r["id"], "reading", r["title"], json.dumps({"text": r["text"], "words": r["words"],
                                                          "level_note": r["level_note"]}, ensure_ascii=False),
              r["cefr"], OSE_SOURCE, OSE_LICENSE) for r in readings])
        rows = []
        for v in vocab:
            m = vi.get(v["word"]) or {}
            rows.append((v["word"], v["rank"], json.dumps(v.get("pos") or []), v.get("cefr"),
                         json.dumps([list(p) for p in v.get("cefr_by_pos") or []]), v["definition_en"],
                         v.get("example_en"), m.get("meaning_vi"), m.get("source"), int(bool(m.get("reviewed"))),
                         json.dumps(v.get("forms") or [v["word"]], ensure_ascii=False), NGSL_SOURCE, NGSL_LICENSE))
        con.executemany(
            "INSERT INTO vocab(word,rank,pos,cefr,cefr_by_pos,definition_en,example_en,meaning_vi,meaning_vi_source,"
            "meaning_vi_reviewed,forms,source,license) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        con.execute("INSERT OR REPLACE INTO kb_meta(key, value) VALUES ('built_at', ?)", (str(time.time_ns()),))
    return {"grammar": len(cards), "vocab": len(vocab), "reading": len(readings)}


def _rows(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def read_vi_csv(path: Path) -> dict[str, dict]:
    """Nghĩa tiếng Việt: `vocab_vi.csv` (Qwen) rồi `vocab_vi_review.csv` cùng thư mục (người dùng chấm) ghi đè."""
    path = Path(path)
    if not path.exists():
        return {}
    out = {r["word"].strip().lower(): {"meaning_vi": r["meaning_vi"].strip(), "source": "qwen", "reviewed": False}
           for r in _rows(path) if r.get("word") and (r.get("meaning_vi") or "").strip()}
    review = path.with_name("vocab_vi_review.csv")
    if review.exists():
        for r in _rows(review):
            w = (r.get("word") or "").strip().lower()
            fixed = (r.get("fixed") or "").strip()
            if fixed:
                out[w] = {"meaning_vi": fixed, "source": "manual", "reviewed": True}
            elif (r.get("correct") or "").strip() == "1" and w in out:
                out[w]["reviewed"] = True
    return out


def _card(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "kc": row["kc"], "title": row["title"], "cefr": row["cefr"], "source": row["source"],
            "license": row["license"], "reviewed": bool(row["reviewed"]), **json.loads(row["body"])}


def get_card(con: sqlite3.Connection, kc: str, include_unreviewed: bool = False) -> dict | None:
    row = con.execute("SELECT * FROM kb_item WHERE kind='grammar' AND kc=?" + ("" if include_unreviewed else
                      " AND reviewed=1"), (kc,)).fetchone()
    return _card(row) if row else None


def list_cards(con: sqlite3.Connection, include_unreviewed: bool = False) -> list[dict]:
    """Thẻ theo thứ tự KC (K1, K2, …, K14)."""
    rows = con.execute("SELECT * FROM kb_item WHERE kind='grammar'" + ("" if include_unreviewed else
                       " AND reviewed=1") + " ORDER BY CAST(substr(kc, 2) AS INTEGER)").fetchall()
    return [_card(r) for r in rows]


def reviewed_kcs(con: sqlite3.Connection) -> set[str]:
    return {r[0] for r in con.execute("SELECT kc FROM kb_item WHERE kind='grammar' AND reviewed=1")}


def _word(row: sqlite3.Row) -> dict:
    d = dict(row)
    for k in ("pos", "cefr_by_pos", "forms"):
        d[k] = json.loads(d[k])
    return d


def get_word(con: sqlite3.Connection, word: str) -> dict | None:
    row = con.execute("SELECT * FROM vocab WHERE word=?", (word,)).fetchone()
    return _word(row) if row else None


def list_words(con: sqlite3.Connection, cefr: str | None, page: int, size: int) -> tuple[list[dict], int]:
    """Từ theo thứ hạng NGSL; cefr = None (tất cả), "none" (chưa xếp cấp) hoặc A1…C2."""
    where, args = "", []
    if cefr == "none":
        where = " WHERE cefr IS NULL"
    elif cefr:
        where, args = " WHERE cefr=?", [cefr]
    total = con.execute("SELECT COUNT(*) FROM vocab" + where, args).fetchone()[0]
    offset = max(page - 1, 0) * size
    if offset >= total:                    # trang quá cuối: trả rỗng, không đưa số khổng lồ vào OFFSET (tràn int64)
        return [], total
    rows = con.execute("SELECT * FROM vocab" + where + " ORDER BY rank IS NULL, rank, word LIMIT ? OFFSET ?",
                       [*args, size, offset]).fetchall()
    return [_word(r) for r in rows], total


def lemma_of(con: sqlite3.Connection, text: str) -> str | None:
    """Một từ (bỏ dấu câu hai đầu, chữ thường) → lemma trong vocab, tra cả dạng chia. Nhiều từ/không có → None."""
    w = re.sub(r"^[^\w']+|[^\w']+$", "", (text or "").strip().lower())
    if not w or not re.fullmatch(r"[\w'’-]+", w):
        return None
    if con.execute("SELECT 1 FROM vocab WHERE word=?", (w,)).fetchone():
        return w
    row = con.execute("SELECT v.word FROM vocab v, json_each(v.forms) f WHERE f.value=? ORDER BY v.rank LIMIT 1",
                      (w,)).fetchone()
    return row[0] if row else None


def kb_version(con: sqlite3.Connection) -> str | None:
    """Dấu phiên bản kho (đổi mỗi lần write_kb); None nếu chưa nạp."""
    row = con.execute("SELECT value FROM kb_meta WHERE key='built_at'").fetchone()
    return row[0] if row else None
