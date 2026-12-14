"""Nạp toàn bộ kho bài tập (ngày 3 + ngày 4) vào bảng `exercise` rồi kiểm tra (ngày 4, bước 5).

Chạy từ thư mục project:  python scripts/load_bank.py
Đọc data/processed/exercises_errant.jsonl và exercises_textbook.jsonl, nạp vào data/app.db
(xóa và nạp lại; từ chối nếu đã có attempt), kiểm tra tiêu chí ngày 4 và ghi bảng đếm
KC × nguồn × độ khó vào data/processed/bank_counts.csv.
"""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.bank.store import check_bank, count_rows, load_exercises  # noqa: E402
from src.config import db_path, load_kcs, load_settings  # noqa: E402
from src.db import connect, create_schema  # noqa: E402
from scripts.classify_grammar_points import classify_all  # noqa: E402

PROCESSED = ROOT / "data" / "processed"
SOURCES = ["exercises_errant.jsonl", "exercises_textbook.jsonl"]
COUNTS = PROCESSED / "bank_counts.csv"
BOTTLENECK = ("K9", "K12")          # roadmap: đếm riêng vì là điểm nghẽn


def read_jsonl(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def main() -> int:
    cfg = load_settings()["bank"]
    kcs = [k["code"] for k in load_kcs()]
    items = []
    for name in SOURCES:
        rows = read_jsonl(PROCESSED / name)
        print(f"  {name:28} {len(rows):7} bài")
        items += rows

    problems = check_bank(items, kcs, cfg["min_per_kc"], cfg["min_levels"])

    con = connect(db_path())
    create_schema(con)
    n = load_exercises(con, items)
    in_db = con.execute("SELECT COUNT(*) FROM exercise").fetchone()[0]
    nulls = con.execute("SELECT COUNT(*) FROM exercise WHERE answer IS NULL OR answer IN ('\"\"', '[]') "
                        "OR difficulty IS NULL OR source IS NULL OR source = '{}'").fetchone()[0]
    print(f"Nạp {n} bài vào {db_path()} (đọc lại: {in_db}; thiếu đáp án/độ khó/nguồn: {nulls})")
    cov = classify_all(con)                       # id bài đổi khi nạp lại: gán lại điểm ngữ pháp
    print("Điểm ngữ pháp (bài có điểm cụ thể / tổng): " + ", ".join(f"{k} {a}/{b}" for k, (a, b) in cov.items()))

    rows = count_rows(items)
    with open(COUNTS, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["kc", "source", "difficulty", "n"])
        w.writerows(rows)

    per_kc = Counter(e["kc"] for e in items)
    types = Counter((e["kc"], e["type"]) for e in items)
    levels = {k: sorted({float(e["difficulty"]) for e in items if e["kc"] == k}) for k in kcs}
    print(f"\n{'KC':4} {'số bài':>7}  mức độ khó               dạng bài")
    for k in kcs:
        t = ", ".join(f"{ty} {c}" for (kk, ty), c in sorted(types.items()) if kk == k)
        mark = "  <- điểm nghẽn" if k in BOTTLENECK else ""
        print(f"{k:4} {per_kc[k]:7}  {str(levels[k]):24} {t}{mark}")
    print(f"\nBảng KC × nguồn × độ khó: {COUNTS}")

    if problems or nulls or in_db != len(items):
        print("\nCHƯA ĐẠT:")
        for p in problems:
            print("  -", p)
        return 1
    print("\nĐạt: mọi KC >= %d bài và >= %d mức độ khó; 0 bài thiếu đáp án, độ khó hoặc nguồn."
          % (cfg["min_per_kc"], cfg["min_levels"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
