"""Chấm DeBERTa (trên máy) các bài W&I 2024 có nhãn CEFR của người chấm, để huấn luyện mô hình ước lượng CEFR.

    python scripts/score_wi2024.py [--limit N]

Chỉ bài >= analysis.cefr_min_words_train từ. Ghi dần vào data/processed/cefr/scores.csv (gitignored — dẫn xuất từ dữ
liệu Cambridge, không công bố); chạy lại thì bỏ qua bài đã chấm. Khoảng 2 giây một bài trên CPU.
"""
import argparse
import csv
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CORPUS = ROOT / "data" / "raw" / "write-and-improve-corpus-2024-v2" / "whole-corpus" / "en-writeandimprove2024-corpus.tsv"
OUT_DIR = ROOT / "data" / "processed" / "cefr"
SCORES = OUT_DIR / "scores.csv"


def labelled_essays(min_words: int, path: Path = CORPUS) -> list[dict]:
    """Bài có nhãn người chấm và đủ dài, theo thứ tự trong file."""
    csv.field_size_limit(2**31 - 1)
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    return [r for r in rows if r["humannotator_cefr_level"] not in ("", "NA")
            and len(r["text"].split()) >= min_words]


def done_ids(path: Path = SCORES) -> set[str]:
    if not path.exists():
        return set()
    with open(path, encoding="utf-8", newline="") as f:
        return {r["essay_id"] for r in csv.DictReader(f)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=None, help="chỉ chấm thêm tối đa N bài (để thử)")
    a = ap.parse_args(argv)
    from src.config import load_criteria, load_settings
    from src.scoring.model import get_scorer
    crit = load_criteria()
    essays = labelled_essays(load_settings()["analysis"]["cefr_min_words_train"])
    seen = done_ids()
    todo = [r for r in essays if r["public_essay_id"] not in seen][:a.limit]
    print(f"{len(essays)} bài có nhãn và đủ dài; đã chấm {len(seen)}; lần này {len(todo)}.", flush=True)
    if not todo:
        return 0
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    scorer = get_scorer()
    new = not SCORES.exists()
    t0 = time.time()
    with open(SCORES, "a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["essay_id", "split", "label", "n_words", *crit])
        for i, r in enumerate(todo, 1):
            s = scorer.score(r["text"])
            w.writerow([r["public_essay_id"], r["split"], r["humannotator_cefr_level"], len(r["text"].split()),
                        *(f"{s[c]:.4f}" for c in crit)])
            f.flush()
            if i % 25 == 0 or i == len(todo):
                el = time.time() - t0
                print(f"  {i}/{len(todo)}  {el / i:.2f} s/bài  còn ~{el / i * (len(todo) - i) / 60:.0f} phút",
                      flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
