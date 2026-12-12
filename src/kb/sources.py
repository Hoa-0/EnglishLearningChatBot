"""Đọc nguồn của kho tri thức trong data/raw/kb/ thành bản ghi Python.

Định dạng file thật (đã xem 2026-12-18):
- `ngsl/NGSL_12_with_English_definitions.xlsx`: 2 cột `Word`, `Definitons` (sic), 2.809 từ, không theo thứ hạng,
  không có từ loại hay câu ví dụ.
- `ngsl/NGSL_12_lemmatized_for_teaching.csv`: vài dòng chú thích `##`, không có dòng tiêu đề; mỗi dòng
  `lemma,dạng1,dạng2,...` (CRLF). Lemma `email` ứng với `e-mail` trong file định nghĩa.
- `ngsl/NGSL_12_stats.csv`: `Lemma,SFI Rank,SFI,Adjusted Frequency per Million (U)`.
- `cefrj/cefrj-vocabulary-profile-1.5.csv`: `headword,pos,CEFR,...` (A1–B2); headword có thể gộp biến thể bằng `/`
  (`a.m./A.M./am/AM`); một từ có thể có nhiều dòng (mỗi từ loại một dòng).
- `cefrj/octanove-vocabulary-profile-c1c2-1.0.csv`: `headword,pos,CEFR,notes` (C1–C2).
- `onestop/{Ele,Int,Adv}-Txt/<tên bài>-{ele,int,adv}.txt`: UTF-8 có BOM, không có dòng tiêu đề; tên bài lấy từ tên
  file (có thể có khoảng trắng).
"""
import csv
import re
from pathlib import Path

from src.kb.xlsx import read_xlsx

ONESTOP_LEVELS = {"ele": "A2", "int": "B1", "adv": "B2"}
ONESTOP_NAMES = {"ele": "Elementary", "int": "Intermediate", "adv": "Advanced"}
CEFR_ORDER = ["A1", "A2", "B1", "B2", "C1", "C2"]


def _key(word: str) -> str:
    """Khóa so khớp giữa các file NGSL: chữ thường, bỏ gạch nối (e-mail ↔ email)."""
    return word.strip().lower().replace("-", "")


def load_ngsl(defs_xlsx: Path, forms_csv: Path, stats_csv: Path) -> list[dict]:
    """Mỗi từ NGSL: word (lemma, chữ thường), rank, definition_en, example_en (None), forms (gồm cả word)."""
    forms: dict[str, tuple[str, list[str]]] = {}
    for line in Path(forms_csv).read_text(encoding="utf-8-sig").splitlines():
        if not line.strip() or line.startswith("##"):
            continue
        parts = [p.strip().lower() for p in line.split(",") if p.strip()]
        forms[_key(parts[0])] = (parts[0], list(dict.fromkeys(parts)))
    with open(stats_csv, encoding="utf-8-sig", newline="") as f:
        ranks = {_key(r["Lemma"]): int(r["SFI Rank"]) for r in csv.DictReader(f)}
    out = []
    for row in read_xlsx(defs_xlsx)[1:]:
        if not row or not row[0].strip():
            continue
        k = _key(row[0])
        word, fs = forms.get(k, (row[0].strip().lower(), [row[0].strip().lower()]))
        alias = row[0].strip().lower()
        if alias not in fs:
            fs = fs + [alias]
        out.append({"word": word, "rank": ranks.get(k), "definition_en": (row[1] if len(row) > 1 else "").strip(),
                    "example_en": None, "forms": fs})
    return out


def _level(s: str) -> str | None:
    s = s.strip().upper()
    return s if s in CEFR_ORDER else None


def load_cefr_levels(paths: list[Path]) -> dict[str, list[tuple[str, str]]]:
    """Từ (chữ thường) → các cặp (từ loại, cấp). File đứng trước được ưu tiên: từ đã có ở file trước thì bỏ qua ở
    file sau (CEFR-J trước Octanove)."""
    levels: dict[str, list[tuple[str, str]]] = {}
    for p in paths:
        this: dict[str, list[tuple[str, str]]] = {}
        with open(p, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                lvl = _level(r.get("CEFR", ""))
                if not lvl:
                    continue
                for variant in r["headword"].split("/"):
                    w = variant.strip().lower()
                    if w and w not in levels:
                        pair = (r["pos"].strip(), lvl)
                        if pair not in this.setdefault(w, []):
                            this[w].append(pair)
        levels.update(this)
    return levels


def attach_levels(vocab: list[dict], levels: dict[str, list[tuple[str, str]]]) -> None:
    """Gán `cefr` (cấp thấp nhất), `cefr_by_pos` và `pos` (từ loại theo CEFR-J/Octanove, NGSL không có)."""
    for v in vocab:
        pairs = next((levels[f] for f in [v["word"], *v.get("forms", [])] if f in levels), [])
        v["cefr_by_pos"] = list(pairs)
        v["pos"] = list(dict.fromkeys(p for p, _ in pairs))
        v["cefr"] = min((lvl for _, lvl in pairs), key=CEFR_ORDER.index) if pairs else None


def load_onestop(root: Path) -> list[dict]:
    """Mỗi bài ở mỗi mức là một mục: id, title, text, words, cefr, level_note."""
    out = []
    for p in sorted(Path(root).glob("*/*.txt")):
        m = re.match(r"(.+)-(ele|int|adv)$", p.stem)
        if not m:
            continue
        title, lvl = m.group(1).strip(), m.group(2)
        text = p.read_text(encoding="utf-8-sig").strip()
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
        out.append({"id": f"reading:ose:{slug}-{lvl}", "title": title, "text": text,
                    "words": len(re.findall(r"[^\W_]+(?:['’][^\W_]+)*", text)), "cefr": ONESTOP_LEVELS[lvl],
                    "level_note": f"Xấp xỉ từ mức {ONESTOP_NAMES[lvl]} của OneStopEnglish"})
    return out
