"""Lấy mẫu câu điền từ (câu ví dụ từ bài đọc) để kiểm tay; mỗi từ tối đa một câu.

    python scripts/check_vocab_examples.py [--db data/app.db] [--n 50] [--seed 7]
    python scripts/check_vocab_examples.py --summarize

Điền cột `valid` = 1 nếu đoán được từ từ ngữ cảnh + gợi ý (chữ cái đầu và nghĩa), 0 nếu không. Mục tiêu ≥ 90%.
File ở .local/ (không đưa lên git).
"""
import argparse
import csv
import random
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import config  # noqa: E402
from src.db import connect  # noqa: E402
from src.vocab.items import fill_item  # noqa: E402

OUT = ROOT / ".local" / "vocab_example_check" / "sample.csv"
FIELDS = ["word", "cefr", "prompt", "answer", "hint", "reading_id", "valid", "note"]


def sample(con: sqlite3.Connection, n: int, seed: int) -> list[dict]:
    words = [r[0] for r in con.execute("SELECT DISTINCT word FROM vocab_example ORDER BY word")]
    rng = random.Random(seed)
    order = rng.sample(words, len(words))
    items = {}
    for w in order:                         # bỏ từ không ra được câu điền (gợi ý chứa chính từ đó)
        if len(items) >= n:
            break
        it = fill_item(con, w, random.Random(f"{seed}:{w}"))
        if it:
            items[w] = it
    rows = []
    for w in sorted(items):
        it = items[w]
        cefr = con.execute("SELECT cefr FROM vocab WHERE word = ?", (w,)).fetchone()[0]
        rows.append({"word": w, "cefr": cefr, "prompt": it["prompt"], "answer": it["answer"][0],
                     "hint": f"{it['hint']['first_letter']} — {it['hint']['meaning']['text']}",
                     "reading_id": it["reading_id"], "valid": "", "note": ""})
    return rows


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})


def summarize(path: Path) -> dict:
    with open(path, encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r["valid"].strip() in ("0", "1")]
    valid = sum(int(r["valid"]) for r in rows)
    return {"n": len(rows), "valid": valid, "rate": valid / len(rows) if rows else 0.0}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", help="DB (mặc định DB của ứng dụng)")
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--summarize", action="store_true", help="tổng hợp file đã chấm tay")
    a = ap.parse_args(argv)
    if a.summarize:
        s = summarize(Path(a.out))
        print(f"Đã chấm {s['n']} câu, hợp lệ {s['valid']} ({s['rate']:.0%}); mục tiêu ≥ 90%.")
        return 0
    db = Path(a.db) if a.db else config.db_path()
    con = connect(db)
    rows = sample(con, a.n, a.seed)
    if not rows:
        print("Chưa có câu ví dụ. Chạy trước: python scripts/build_vocab_examples.py")
        return 1
    write_csv(rows, Path(a.out))
    print(f"Ghi {len(rows)} câu vào {a.out}. Điền cột valid (1/0), rồi chạy lại với --summarize.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
