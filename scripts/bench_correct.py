"""Đo thời gian sửa (chẩn đoán) một bài ~250 từ trên máy phục vụ.

    python scripts/bench_correct.py [--n 5] [--words 250]
Cần máy phục vụ (TLCN_SERVE_URL). Bài lấy từ ELLIPSE (chỉ đọc), seed cố định. Ghi data/processed/correction_speed.json
(chỉ tên máy chủ, không ghi URL đầy đủ hay khóa).
"""
import argparse
import csv
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def summary(texts: list[str], secs: list[float]) -> dict:
    """Kết quả đo; không ghi địa chỉ máy phục vụ (tên miền tunnel) vào file sẽ commit."""
    return {"n": len(secs), "words_mean": round(sum(len(t.split()) for t in texts) / len(texts), 1),
            "seconds_mean": round(sum(secs) / len(secs), 2), "seconds_max": round(max(secs), 2)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--words", type=int, default=250)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    from src import config
    from src.diagnosis.service import diagnose_essay, serve_from_config
    from src.prompts import ELLIPSE
    config.load_env()
    cfg = config.load_settings()
    serve = serve_from_config(cfg)
    if serve is None:
        print("Cần máy phục vụ: chạy notebooks/model_serve.ipynb và đặt TLCN_SERVE_URL (+ TLCN_SERVE_KEY) trong .env.")
        raise SystemExit(1)
    with open(ELLIPSE, encoding="utf-8", newline="") as f:
        rows = [r["full_text"] for r in csv.DictReader(f) if abs(len(r["full_text"].split()) - a.words) <= 20]
    texts = random.Random(a.seed).sample(rows, min(a.n, len(rows)))
    secs = []
    for t in texts:
        t0 = time.time()
        diagnose_essay(t, {c: 3.0 for c in config.load_criteria()}, serve.corrector, cfg)   # chỉ đo thời gian
        secs.append(time.time() - t0)
        print(f"  {len(t.split())} từ: {secs[-1]:.1f} s")
    out = summary(texts, secs)
    path = ROOT / "data" / "processed" / "correction_speed.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Trung bình {out['seconds_mean']} s, lớn nhất {out['seconds_max']} s → {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
