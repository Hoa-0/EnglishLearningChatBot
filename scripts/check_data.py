"""Kiểm tra dữ liệu đã tải vào data/raw.  Chạy:  python scripts/check_data.py

Cấu trúc mong đợi (giải nén nguyên gói vào data/raw):
  wi+locness/json/{A,B,C}.train.json, wi+locness/m2/*.bea19.m2      W&I+LOCNESS v2.1 (BEA-2019)
  fce/json/fce.train.json, fce/m2/*.bea19.m2                         FCE v2.1 (BEA-2019)
  nucle/bea2019/nucle.train.gold.bea19.m2                            NUCLE (Hugging Face nusnlp/NUCLE)
  write-and-improve-corpus-2024-v2/                                  Write & Improve Corpus 2024 v2
  ellipse/*.csv                                                      ELLIPSE (GitHub)

Cuối cùng in bảng số lỗi theo KC (theo nhãn ERRANT trong config/kc.yaml) để xem trước ngày 3.
"""
import collections
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
sys.path.insert(0, str(ROOT))

EXPECTED_WI_TRAIN = {"A": 1300, "B": 1000, "C": 700}
WI24 = RAW / "write-and-improve-corpus-2024-v2"
NUCLE_M2 = RAW / "nucle" / "bea2019" / "nucle.train.gold.bea19.m2"

csv.field_size_limit(2**31 - 1)


def count_lines(p: Path) -> int:
    with open(p, encoding="utf-8") as f:
        return sum(1 for line in f if line.strip())


def m2_sentences(p: Path) -> int:
    with open(p, encoding="utf-8") as f:
        return sum(1 for line in f if line.startswith("S "))


def find_one(pattern: str, base: Path = RAW) -> Path | None:
    hits = sorted(base.rglob(pattern))
    return hits[0] if hits else None


# --- từng nguồn ----------------------------------------------------------
def check_wi() -> bool:
    print("== W&I+LOCNESS v2.1 ==")
    ok = True
    for level, expected in EXPECTED_WI_TRAIN.items():
        f = find_one(f"{level}.train.json", RAW / "wi+locness")
        if not f:
            print(f"  {level}.train.json: KHÔNG TÌM THẤY")
            ok = False
            continue
        n = count_lines(f)
        ok &= n == expected
        print(f"  {level}.train: {n} bài  [{'OK' if n == expected else f'LỆCH, mong đợi {expected}'}]")
    m2 = sorted((RAW / "wi+locness").rglob("*.bea19.m2"))
    print(f"  file M2: {len(m2)}")
    return ok and bool(m2)


def check_fce() -> bool:
    print("== FCE v2.1 ==")
    f = find_one("fce.train.json", RAW / "fce")
    m2 = sorted((RAW / "fce").rglob("*.bea19.m2"))
    if f:
        print(f"  fce.train: {count_lines(f)} bài trả lời (mỗi bài thi gồm 2 bài)")
    print(f"  file M2: {len(m2)}")
    return bool(f) and bool(m2)


def check_nucle() -> bool:
    print("== NUCLE ==")
    if not NUCLE_M2.exists():
        print(f"  KHÔNG TÌM THẤY {NUCLE_M2.relative_to(RAW)}")
        return False
    print(f"  {NUCLE_M2.relative_to(RAW)}: {m2_sentences(NUCLE_M2)} câu")
    print("  Chỉ dùng file bea2019 (nhãn ERRANT); KHÔNG dùng data/conll14st-preprocessed.m2 (nhãn NUCLE cũ).")
    print("  NUCLE không có nhãn CEFR (sinh viên đại học) — ngày 3 coi là cấp C.")
    return True


def check_wi2024() -> bool:
    print("== Write & Improve Corpus 2024 v2 ==")
    if not WI24.exists():
        print("  KHÔNG TÌM THẤY thư mục")
        return False
    ok = True
    corpus = WI24 / "whole-corpus" / "en-writeandimprove2024-corpus.tsv"
    prompts = WI24 / "whole-corpus" / "en-writeandimprove2024-prompts-info.tsv"
    if corpus.exists():
        with open(corpus, encoding="utf-8") as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        first = sum(r["is_first_version"] == "TRUE" for r in rows)
        final = sum(r["is_final_version"] == "TRUE" for r in rows)
        human = sum(r["humannotator_cefr_level"] != "NA" for r in rows)
        vi = sum(r["language"] == "Vietnamese" for r in rows)
        ok &= len(rows) == 23216 and first == 5050 and final == 5050
        print(f"  corpus.tsv: {len(rows)} bài (mong đợi 23216); bản đầu {first}, bản cuối {final} (mong đợi 5050)")
        print(f"  có CEFR người chấm: {human}; người học L1 tiếng Việt: {vi} bài")
    else:
        print("  thiếu whole-corpus/en-writeandimprove2024-corpus.tsv")
        ok = False
    if prompts.exists():
        print(f"  prompts-info.tsv: {count_lines(prompts) - 1} đề")
    for ver in ("first", "final"):
        p = WI24 / f"user-prompt-{ver}-versions" / f"en-writeandimprove2024-{ver}-versions-train-sentences.m2"
        if p.exists():
            print(f"  M2 {ver} train: {m2_sentences(p)} câu")
        else:
            print(f"  thiếu M2 {ver} train")
            ok = False
    return ok


def check_ellipse() -> bool:
    print("== ELLIPSE ==")
    files = sorted((RAW / "ellipse").rglob("*.csv")) if (RAW / "ellipse").exists() else []
    if not files:
        print("  KHÔNG TÌM THẤY file csv trong data/raw/ellipse")
        return False
    needed = ["cohesion", "syntax", "vocabulary", "phraseology", "grammar", "conventions"]
    found_all = False
    for p in files:
        with open(p, encoding="utf-8", errors="replace") as f:
            reader = csv.reader(f)
            cols = [c.lower() for c in next(reader)]
            n = sum(1 for _ in reader)
        missing = [c for c in needed if not any(c in h for h in cols)]
        found_all |= not missing
        print(f"  {p.relative_to(RAW)}: {n} dòng; thiếu cột: {missing or 'không'}")
    return found_all


# --- xem trước số lỗi theo KC ----------------------------------------------
def kc_preview() -> None:
    try:
        from src.config import load_kcs
    except ImportError as e:  # chưa cài pyyaml
        print(f"\n(Bỏ qua bảng KC: {e})")
        return
    type_to_kc = {t: k["code"] for k in load_kcs() for t in k["errant"]}
    sources = {
        "W&I": sorted((RAW / "wi+locness").rglob("[ABC].train.gold.bea19.m2")),
        "FCE": sorted((RAW / "fce").rglob("fce.train.gold.bea19.m2")),
        "NUCLE": [NUCLE_M2] if NUCLE_M2.exists() else [],
        "W&I24": sorted(WI24.rglob("*-first-versions-train-sentences.m2")) if WI24.exists() else [],
    }
    table = {name: collections.Counter() for name in sources}
    for name, files in sources.items():
        for p in files:
            with open(p, encoding="utf-8") as f:
                for line in f:
                    if not line.startswith("A "):
                        continue
                    parts = line.rstrip("\n").split("|||")
                    if parts[-1].strip() != "0":          # chỉ người gán số 0
                        continue
                    t = parts[1]
                    label = t.split(":", 1)[1] if t[:2] in ("M:", "R:", "U:") else t
                    kc = type_to_kc.get(label)
                    if kc:
                        table[name][kc] += 1
    codes = [k["code"] for k in load_kcs()]
    names = list(sources)
    print("\n== Số lỗi theo KC (người gán 0, tập train; W&I24 = bản đầu) ==")
    print("KC    " + "".join(f"{n:>9}" for n in names) + f"{'Tổng':>9}")
    for c in codes:
        vals = [table[n][c] for n in names]
        print(f"{c:<6}" + "".join(f"{v:>9}" for v in vals) + f"{sum(vals):>9}")
    print("K12 không có nhãn ERRANT tương ứng: lấy bài từ giáo trình (ngày 4).")


def main() -> int:
    if not RAW.exists():
        print(f"Không có {RAW}")
        return 1
    results = {
        "W&I": check_wi(),
        "FCE": check_fce(),
        "NUCLE": check_nucle(),
        "W&I24": check_wi2024(),
        "ELLIPSE": check_ellipse(),
    }
    kc_preview()
    print("\nTổng kết:", ", ".join(f"{k}={'OK' if v else 'CHƯA'}" for k, v in results.items()))
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
