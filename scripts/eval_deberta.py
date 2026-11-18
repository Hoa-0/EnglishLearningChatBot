"""Chấm lại 392 bài eval trên máy và so với run_info.json của notebook (kiểm tra tái lập, ngày 2).

Chạy từ thư mục project:  python scripts/eval_deberta.py
Tính giống mục 6 của notebooks/model_deberta_final.ipynb: bản đầy đủ và bản 200 từ đầu,
max_length = scoring.eval_max_length (1024, như lúc huấn luyện).
Ghi data/processed/deberta_eval_preds.csv và in bảng so sánh.
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config import load_criteria, load_settings  # noqa: E402
from src.scoring.model import get_scorer  # noqa: E402

ELLIPSE = ROOT / "data" / "raw" / "ellipse" / "ELLIPSE_Final_github_train.csv"
OUT = ROOT / "data" / "processed" / "deberta_eval_preds.csv"
SHORT_WORDS = 200          # như SHORT_EVAL_WORDS của notebook
LONG_WORDS = 300           # bài > 300 từ dùng để đo độ lệch khi cắt ngắn
TOLERANCE = 0.005          # chênh lệch RMSE chấp nhận được so với Colab (GPU vs CPU)


def rmse(p: np.ndarray, t: np.ndarray) -> np.ndarray:
    return np.sqrt(((p - t) ** 2).mean(axis=0))


def main() -> int:
    cfg = load_settings()["scoring"]
    crit = load_criteria()
    model_dir = ROOT / cfg["model_dir"]
    ids = pd.read_csv(model_dir / "eval_ids.csv", dtype=str)["text_id"].tolist()
    run = json.loads((model_dir / "run_info.json").read_text(encoding="utf-8"))["eval"]

    # File ELLIPSE mất số 0 đầu ở mã toàn chữ số (078201045481 -> 78201045481): so khớp sau khi bỏ số 0 đầu
    df = pd.read_csv(ELLIPSE, dtype={"text_id_kaggle": str})
    df.index = df["text_id_kaggle"].str.lstrip("0")
    keys = [i.lstrip("0") for i in ids]
    missing = [i for i, k in zip(ids, keys) if k not in df.index]
    if missing:
        print(f"Thiếu {len(missing)} bài eval trong ELLIPSE, ví dụ {missing[:3]}")
        return 1
    ev = df.loc[keys]
    texts = ev["full_text"].tolist()
    shorts = [" ".join(t.split()[:SHORT_WORDS]) for t in texts]
    truth = ev[[c.capitalize() for c in crit]].to_numpy(dtype=np.float64)

    scorer = get_scorer()
    L = cfg["eval_max_length"]
    t0 = time.time()
    full = np.array([[s[c] for c in crit] for s in scorer.score_batch(texts, max_length=L)])
    print(f"Chấm {len(texts)} bài đầy đủ: {time.time() - t0:.0f} giây")
    t0 = time.time()
    short = np.array([[s[c] for c in crit] for s in scorer.score_batch(shorts, max_length=L)])
    print(f"Chấm {len(texts)} bản {SHORT_WORDS} từ: {time.time() - t0:.0f} giây")

    long_mask = np.array([len(t.split()) > LONG_WORDS for t in texts])
    rf, rs = rmse(full, truth), rmse(short, truth)
    drop = (short[long_mask] - full[long_mask]).mean(axis=0)
    local = {}
    for i, c in enumerate(crit):
        local[f"rmse_{c}"], local[f"short_rmse_{c}"], local[f"len_drop_{c}"] = rf[i], rs[i], drop[i]
    local["mcrmse"], local["mcrmse_short"] = rf.mean(), rs.mean()
    local["pred_std_ratio"] = float((full.std(axis=0) / truth.std(axis=0)).mean())

    pd.DataFrame({"text_id": ids,
                  **{f"full_{c}": full[:, i] for i, c in enumerate(crit)},
                  **{f"short_{c}": short[:, i] for i, c in enumerate(crit)}}).to_csv(OUT, index=False)

    print(f"\n{'chỉ số':28} {'máy':>8} {'Colab':>8} {'lệch':>8}")
    worst = 0.0
    for k, v in local.items():
        d = v - run[k]
        worst = max(worst, abs(d))
        print(f"{k:28} {v:8.4f} {run[k]:8.4f} {d:+8.4f}")
    ok = worst <= TOLERANCE
    print(f"\nLệch lớn nhất {worst:.4f} -> {'KHỚP' if ok else 'KHÔNG KHỚP'} (ngưỡng {TOLERANCE})")
    print(f"Đã ghi {OUT}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
