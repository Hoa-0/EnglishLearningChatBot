"""Lấy mẫu câu hỏi đọc hiểu đã qua kiểm tra tự động để kiểm tay (mục tiêu ≥ 90% hợp lệ).

    python scripts/check_reading_questions.py [--n 50] [--seed 7]     # -> .local/reading_check/sample.csv
    python scripts/check_reading_questions.py --summarize

Câu hợp lệ: hỏi đúng nội dung bài, đúng một đáp án đúng, phương án sai rõ ràng sai, tiếng Anh vừa cấp bài.
"""
import argparse
import csv
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import config  # noqa: E402
from src.reading.generate import read_rows  # noqa: E402

OUT = ROOT / ".local" / "reading_check" / "sample.csv"
FIELDS = ["reading_id", "cefr", "kind", "question", "A", "B", "C", "D", "key", "evidence", "valid", "note"]


def sample(path, n: int, seed: int) -> list[dict]:
    pool = []
    for rid, row in sorted(read_rows(Path(path)).items()):
        if row.get("status") != "ok":
            continue
        for i, q in enumerate(row.get("questions") or []):
            if q.get("passed"):
                pool.append((rid, row.get("cefr"), i, q))
    picked = sorted(random.Random(seed).sample(pool, min(n, len(pool))), key=lambda x: (x[0], x[2]))
    return [{"reading_id": rid, "cefr": cefr, "kind": q["kind"], "question": q["question"],
             **{"ABCD"[j]: o for j, o in enumerate(q["options"])}, "key": "abcd"[q["answer"]],
             "evidence": q.get("evidence") or "", "valid": "", "note": ""} for rid, cefr, _, q in picked]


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
    cfg = config.load_settings()["reading"]
    ap.add_argument("--n", type=int, default=int(cfg["check_sample"]))
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--summarize", action="store_true")
    a = ap.parse_args(argv)
    if a.summarize:
        s = summarize(Path(a.out))
        print(f"Đã chấm {s['n']} câu, hợp lệ {s['valid']} ({s['rate']:.0%}); mục tiêu ≥ 90%.")
        return 0
    rows = sample(ROOT / cfg["questions_file"], a.n, a.seed)
    if not rows:
        print("Chưa có câu hỏi nào qua kiểm tra: chạy generate_reading_questions.py --serve trước.")
        return 1
    write_csv(rows, Path(a.out))
    print(f"Ghi {len(rows)} câu vào {a.out}. Cột key là đáp án đúng (thứ tự phương án như lúc sinh). "
          "Điền valid (1/0), rồi chạy --summarize.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
