"""Lấy mẫu nghĩa tiếng Việt (do Qwen dịch) để kiểm tay, và tổng hợp tỉ lệ sai.

    python scripts/review_vocab_sample.py [--db bản_sao.db]   # ghi .local/vocab_review/vocab_vi_review.csv
    python scripts/review_vocab_sample.py --summarize           # đọc file đã chấm -> data/processed/kb/vocab_review.json

Chấm: cột correct = 1 (nghĩa đúng) / 0 (sai); nghĩa sai thì ghi nghĩa đúng vào cột fixed. Sau đó chép file đã chấm
sang data/processed/kb/vocab_vi_review.csv rồi chạy build_kb.py: nghĩa đã kiểm mất nhãn "chưa kiểm", nghĩa sửa
được nạp với nguồn "manual".
"""
import argparse
import csv
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OUT = ROOT / ".local" / "vocab_review" / "vocab_vi_review.csv"
FIELDS = ["word", "pos", "definition_en", "meaning_vi", "correct", "fixed"]


def sample(words: list[str], n: int, seed: int) -> list[str]:
    """n từ ngẫu nhiên (tất định theo seed), giữ thứ tự trong danh sách gốc."""
    if len(words) <= n:
        return list(words)
    picked = set(random.Random(seed).sample(words, n))
    return [w for w in words if w in picked]


def summarize(path: Path) -> dict:
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    graded = [r for r in rows if (r.get("correct") or "").strip() in ("0", "1")]
    wrong = sum(r["correct"].strip() == "0" for r in graded)
    return {"n": len(rows), "graded": len(graded), "wrong": wrong,
            "wrong_rate": wrong / len(graded) if graded else None}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", help="DB đã nạp nghĩa tiếng Việt (mặc định DB của ứng dụng)")
    ap.add_argument("--summarize", action="store_true", help="tổng hợp file đã chấm")
    args = ap.parse_args(argv)
    from src import config
    settings = config.load_settings()["kb"]
    if args.summarize:
        if not OUT.exists():
            print(f"Chưa có {OUT.relative_to(ROOT)}: chạy script không kèm --summarize trước.")
            return 1
        res = summarize(OUT)
        dest = ROOT / settings["processed_dir"] / "vocab_review.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(res, indent=2), encoding="utf-8")
        rate = "—" if res["wrong_rate"] is None else f"{res['wrong_rate']:.1%}"
        print(f"Đã chấm {res['graded']}/{res['n']}, sai {res['wrong']} ({rate}). Ghi {dest.relative_to(ROOT)}.")
        return 0
    from src.db import connect
    con = connect(Path(args.db) if args.db else config.db_path())
    rows = {r["word"]: r for r in con.execute(
        "SELECT word, pos, definition_en, meaning_vi FROM vocab WHERE meaning_vi_source='qwen' ORDER BY rank")}
    if not rows:
        print("Chưa có nghĩa do Qwen dịch trong DB: chạy translate_vocab.py --serve rồi build_kb.py.")
        return 1
    if OUT.exists():
        print(f"{OUT.relative_to(ROOT)} đã có (có thể đã chấm dở); xóa file đó nếu muốn lấy mẫu lại.")
        return 1
    picked = sample(list(rows), settings["review_sample"], settings["review_seed"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        for word in picked:
            r = rows[word]
            w.writerow({"word": word, "pos": ", ".join(json.loads(r["pos"])), "definition_en": r["definition_en"],
                        "meaning_vi": r["meaning_vi"], "correct": "", "fixed": ""})
    print(f"Ghi {OUT.relative_to(ROOT)} ({len(picked)} từ). Chấm cột correct (1/0), ghi nghĩa đúng vào fixed nếu sai.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
