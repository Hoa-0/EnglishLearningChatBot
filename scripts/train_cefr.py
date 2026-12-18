"""Huấn luyện mô hình ước lượng CEFR (hồi quy thứ bậc) từ điểm DeBERTa đã chấm của W&I 2024.

    python scripts/score_wi2024.py      # trước: chấm DeBERTa (đệm data/processed/cefr/scores.csv)
    python scripts/train_cefr.py

Chia train/dev/test theo cột `split` của bộ dữ liệu (đã tách theo người viết). Chọn hệ số L2 theo log-loss trên dev,
huấn luyện lại trên train, báo cáo trên test (toàn bộ và bài >= 150 từ — độ dài tối thiểu của ứng dụng): đúng nấc,
lệch tối đa một nấc, tỉ lệ nhãn thật nằm trong khoảng hiển thị, độ rộng trung bình của khoảng, và mốc "luôn đoán nấc
phổ biến nhất". Ghi data/processed/cefr/report.json và models/cefr/cefr_v1.json (cả hai gitignored).
"""
import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.score_wi2024 import CORPUS, OUT_DIR, SCORES  # noqa: E402

L2_GRID = [1e-3, 3e-3, 1e-2, 3e-2, 0.1, 0.3, 1.0, 3.0, 10.0]
APP_MIN_WORDS = 150


def load_rows(scores_path: Path = SCORES, corpus: Path = CORPUS) -> list[dict]:
    csv.field_size_limit(2**31 - 1)
    with open(corpus, encoding="utf-8") as f:
        texts = {r["public_essay_id"]: r["text"] for r in csv.DictReader(f, delimiter="\t")}
    with open(scores_path, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["text"] = texts[r["essay_id"]]
    return rows


def design(rows: list[dict], window: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    from src.analysis.cefr import LEVELS, features, map_label
    from src.analysis.report import essay_stats
    from src.config import load_criteria
    crit = load_criteria()
    X = np.array([features({c: float(r[c]) for c in crit}, essay_stats(r["text"], window)) for r in rows])
    y = np.array([LEVELS.index(map_label(r["label"])) for r in rows])
    n = np.array([int(r["n_words"]) for r in rows])
    return X, y, n


def metrics(probs: np.ndarray, y: np.ndarray, mass: float, majority: int) -> dict:
    from src.analysis.cefr import interval
    iv = [interval(p, mass) for p in probs]
    pred = np.array([m for _, _, m in iv])
    return {"n": int(len(y)),
            "exact": float((pred == y).mean()),
            "within_one": float((np.abs(pred - y) <= 1).mean()),
            "within_interval": float(np.mean([lo <= t <= hi for (lo, hi, _), t in zip(iv, y)])),
            "mean_width": float(np.mean([hi - lo + 1 for lo, hi, _ in iv])),
            "baseline_exact": float((y == majority).mean()),
            "baseline_within_one": float((np.abs(y - majority) <= 1).mean())}


def log_loss(probs: np.ndarray, y: np.ndarray) -> float:
    return float(-np.log(np.clip(probs[np.arange(len(y)), y], 1e-12, None)).mean())


def train(rows: list[dict], window: int, mass: float) -> tuple[dict, dict]:
    from src.analysis.cefr import LEVELS, fit_ordinal, predict_proba
    X, y, n = design(rows, window)
    split = np.array([r["split"] for r in rows])
    tr, dv, te = split == "train", split == "dev", split == "test"
    mean, std = X[tr].mean(0), X[tr].std(0)
    std = np.where(std > 1e-9, std, 1.0)
    Z = (X - mean) / std
    grid = []
    for l2 in L2_GRID:
        m = fit_ordinal(Z[tr], y[tr], l2)
        grid.append({"l2": l2, "dev_log_loss": log_loss(predict_proba(m, Z[dv]), y[dv])})
        print(f"  L2 {l2:g}: log-loss dev {grid[-1]['dev_log_loss']:.4f}", flush=True)
    best = min(grid, key=lambda g: g["dev_log_loss"])["l2"]
    model = fit_ordinal(Z[tr], y[tr], best)
    majority = int(np.bincount(y[tr], minlength=len(LEVELS)).argmax())
    pt = predict_proba(model, Z[te])
    long_ = n[te] >= APP_MIN_WORDS
    report = {"n": {"train": int(tr.sum()), "dev": int(dv.sum()), "test": int(te.sum())},
              "label_counts_train": {lvl: int(c) for lvl, c in zip(LEVELS, np.bincount(y[tr], minlength=len(LEVELS)))},
              "interval_mass": mass, "l2_grid": grid, "l2": best, "majority": LEVELS[majority],
              "test_all": metrics(pt, y[te], mass, majority),
              f"test_{APP_MIN_WORDS}w": metrics(pt[long_], y[te][long_], mass, majority),
              "test_log_loss": log_loss(pt, y[te])}
    from src.config import load_criteria
    data = {"version": "cefr_v1", "levels": LEVELS, "feature_names": load_criteria() + ["avg_sentence_len", "mattr"],
            "mean": mean.tolist(), "std": std.tolist(), "w": model["w"], "cuts": model["cuts"], "l2": best,
            "mattr_window": window, "test": report[f"test_{APP_MIN_WORDS}w"]}
    return data, report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "models" / "cefr" / "cefr_v1.json")
    a = ap.parse_args(argv)
    from src.config import load_settings
    cfg = load_settings()["analysis"]
    rows = load_rows()
    print(f"{len(rows)} bài đã chấm.", flush=True)
    data, report = train(rows, cfg["mattr_window"], cfg["cefr_interval_mass"])
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    for key in ("test_all", f"test_{APP_MIN_WORDS}w"):
        m = report[key]
        print(f"{key} (n={m['n']}): đúng nấc {m['exact']:.1%} (mốc {m['baseline_exact']:.1%}), "
              f"±1 nấc {m['within_one']:.1%} (mốc {m['baseline_within_one']:.1%}), "
              f"trong khoảng {m['within_interval']:.1%}, rộng TB {m['mean_width']:.2f} nấc")
    empty = [lvl for lvl, c in report["label_counts_train"].items() if c == 0]
    if empty:
        print(f"CẢNH BÁO: nấc {', '.join(empty)} không có bài huấn luyện nào — mô hình gần như không thể ước lượng các "
              "nấc này; chấm thêm bài (score_wi2024.py) hoặc gộp nấc trước khi dùng.")
    print(f"L2 = {report['l2']:g}. Ghi {a.out.relative_to(ROOT)} và data/processed/cefr/report.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
