"""Chấm bộ chấm điểm 6 tiêu chí trên TẬP KIỂM THỬ RIÊNG của ELLIPSE (chưa dùng khi huấn luyện hay chọn checkpoint).

    python scripts/eval_deberta_test.py                 # chấm cả tập (CPU, vài giờ; chạy tiếp được nếu bị dừng)
    python scripts/eval_deberta_test.py --limit 20      # thử nhanh 20 bài đầu (ghi vào thư mục *_quick)
    python scripts/eval_deberta_test.py --summarize     # chỉ tính lại chỉ số từ preds.csv đã có
    python scripts/eval_deberta_test.py --serve         # chấm qua máy phục vụ GPU (.env), vài phút

--serve: máy phục vụ phải chạy DEBERTA_MAX_LENGTH = scoring.eval_max_length (1024; mặc định của máy phục vụ là 512 như
ứng dụng). Trước khi chấm tập kiểm thử, chấm lại 392 bài eval qua máy phục vụ và so với run_info.json; lệch quá
SERVE_TOLERANCE (vd. máy phục vụ còn để 512) thì dừng, không chấm.

Đọc data/raw/ellipse/ELLIPSE_Final_github_test.zip ngay trong bộ nhớ (không giải nén ra đĩa; mật khẩu công bố trong
README của bộ dữ liệu). Trước khi chấm kiểm không có text_id hay văn bản nào trùng tập train.
Cách chấm giống scripts/eval_deberta.py: bản đầy đủ và bản 200 từ đầu, max_length = scoring.eval_max_length.
Chỉ số: RMSE từng tiêu chí, MCRMSE, khoảng tin cậy bootstrap (lấy mẫu lại bài, seed cố định), mốc đoán trung bình
tập train, tỉ lệ độ lệch chuẩn dự đoán/thật.
Ra: data/processed/deberta_test/preds.csv (text_id + điểm dự đoán, không chép văn bản), summary.json.
"""
import argparse
import json
import sys
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config import load_criteria, load_settings  # noqa: E402

RAW = ROOT / "data" / "raw" / "ellipse"
TRAIN = RAW / "ELLIPSE_Final_github_train.csv"
TEST_ZIP = RAW / "ELLIPSE_Final_github_test.zip"
TEST_MEMBER = "ELLIPSE_Final_github_test.csv"
TEST_PASSWORD = b"ellipse_test"          # công bố trong data/raw/ellipse/README.md
OUT = ROOT / "data" / "processed" / "deberta_test"
ID = "text_id_kaggle"
SHORT_WORDS = 200
CHUNK = 40                               # số bài chấm giữa hai lần ghi preds.csv
BOOTSTRAP = 10_000
SEED = 42
SERVE_TOLERANCE = 0.005                  # như scripts/eval_deberta.py (GPU so với CPU)


def load_test() -> pd.DataFrame:
    with zipfile.ZipFile(TEST_ZIP) as z, z.open(TEST_MEMBER, pwd=TEST_PASSWORD) as f:
        df = pd.read_csv(f, dtype={ID: str})
    df[ID] = df[ID].str.lstrip("0")
    return df


def overlap_with_train(test: pd.DataFrame, train: pd.DataFrame) -> dict:
    ids = set(train[ID].astype(str).str.lstrip("0"))
    texts = set(train["full_text"].str.strip())
    return {"ids": int(test[ID].isin(ids).sum()), "texts": int(test["full_text"].str.strip().isin(texts).sum())}


def rmse(p: np.ndarray, t: np.ndarray) -> np.ndarray:
    return np.sqrt(((p - t) ** 2).mean(axis=0))


def bootstrap_mcrmse(p: np.ndarray, t: np.ndarray, n: int = BOOTSTRAP, seed: int = SEED) -> tuple[float, float]:
    """Khoảng 95% (phân vị) của MCRMSE khi lấy mẫu lại bài có hoàn lại."""
    rng = np.random.default_rng(seed)
    sq = (p - t) ** 2
    idx = rng.integers(0, len(t), size=(n, len(t)))
    vals = np.sqrt(sq[idx].mean(axis=1)).mean(axis=1)
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


def metrics(pred: np.ndarray, truth: np.ndarray, crit: list[str], train_mean: np.ndarray) -> dict:
    r = rmse(pred, truth)
    lo, hi = bootstrap_mcrmse(pred, truth)
    base = rmse(np.broadcast_to(train_mean, truth.shape), truth)
    return {"mcrmse": float(r.mean()), "mcrmse_ci95": [lo, hi],
            "rmse": {c: float(r[i]) for i, c in enumerate(crit)},
            "baseline_train_mean_mcrmse": float(base.mean()),
            "pred_std_ratio": float((pred.std(axis=0) / truth.std(axis=0)).mean())}


def remote_scorer():
    from src.config import load_env
    from src.diagnosis.service import serve_from_config
    load_env()
    serve = serve_from_config(load_settings())
    if serve is None:
        raise SystemExit("Chưa đặt TLCN_SERVE_URL trong .env.")
    return serve.scorer


def check_serve_matches_eval(scorer, crit: list[str]) -> float:
    """MCRMSE của 392 bài eval chấm qua máy phục vụ trừ số trong run_info.json (bản đầy đủ, max_len 1024)."""
    cfg = load_settings()["scoring"]
    model_dir = ROOT / cfg["model_dir"]
    ids = [i.lstrip("0") for i in pd.read_csv(model_dir / "eval_ids.csv", dtype=str)["text_id"]]
    run = json.loads((model_dir / "run_info.json").read_text(encoding="utf-8"))["eval"]
    df = pd.read_csv(TRAIN, dtype={ID: str})
    df.index = df[ID].str.lstrip("0")
    ev = df.loc[ids]
    pred = np.array([[s[c] for c in crit] for t0 in range(0, len(ev), CHUNK)
                     for s in scorer.score_batch(ev["full_text"].iloc[t0:t0 + CHUNK].tolist())])
    got = float(rmse(pred, ev[[c.capitalize() for c in crit]].to_numpy(dtype=np.float64)).mean())
    print(f"Kiểm máy phục vụ trên {len(ev)} bài eval: MCRMSE {got:.4f}, run_info {run['mcrmse']:.4f}")
    return got - run["mcrmse"]


def score_missing(test: pd.DataFrame, crit: list[str], preds_path: Path, scorer=None) -> None:
    done = set(pd.read_csv(preds_path, dtype={"text_id": str})["text_id"]) if preds_path.exists() else set()
    todo = test[~test[ID].isin(done)]
    if todo.empty:
        return
    if scorer is None:
        from src.scoring.model import get_scorer
        scorer = get_scorer()
    L = load_settings()["scoring"]["eval_max_length"]
    t0, n0 = time.time(), len(done)
    for s in range(0, len(todo), CHUNK):
        part = todo.iloc[s:s + CHUNK]
        texts = part["full_text"].tolist()
        shorts = [" ".join(x.split()[:SHORT_WORDS]) for x in texts]
        full = scorer.score_batch(texts, max_length=L)
        short = scorer.score_batch(shorts, max_length=L)
        rows = pd.DataFrame({"text_id": part[ID].tolist(),
                             **{f"full_{c}": [x[c] for x in full] for c in crit},
                             **{f"short_{c}": [x[c] for x in short] for c in crit}})
        rows.to_csv(preds_path, mode="a", header=not preds_path.exists(), index=False)
        n = n0 + s + len(part)
        rate = (time.time() - t0) / (s + len(part))
        print(f"  {n}/{len(test)} bài, {rate:.1f} s/bài, còn ~{rate * (len(test) - n) / 60:.0f} phút", flush=True)


def summarize(test: pd.DataFrame, train: pd.DataFrame, crit: list[str], preds_path: Path, overlap: dict,
              scored_on: str) -> dict:
    preds = pd.read_csv(preds_path, dtype={"text_id": str}).drop_duplicates("text_id").set_index("text_id")
    t = test.set_index(ID).loc[[i for i in test[ID] if i in preds.index]]
    cols = [c.capitalize() for c in crit]
    truth = t[cols].to_numpy(dtype=np.float64)
    train_mean = train[cols].to_numpy(dtype=np.float64).mean(axis=0)
    full = preds.loc[t.index, [f"full_{c}" for c in crit]].to_numpy()
    short = preds.loc[t.index, [f"short_{c}" for c in crit]].to_numpy()
    words = t["full_text"].str.split().str.len()
    return {"n_test": int(len(test)), "n_scored": int(len(t)), "overlap_with_train": overlap,
            "words_median": float(words.median()), "n_over_200_words": int((words > SHORT_WORDS).sum()),
            "max_length": load_settings()["scoring"]["eval_max_length"], "scored_on": scored_on, "bootstrap": BOOTSTRAP, "seed": SEED,
            "full": metrics(full, truth, crit, train_mean), "short_200w": metrics(short, truth, crit, train_mean)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, help="chỉ chấm n bài đầu (thử nhanh)")
    ap.add_argument("--summarize", action="store_true", help="không chấm, chỉ tính lại từ preds.csv")
    ap.add_argument("--serve", action="store_true", help="chấm qua máy phục vụ GPU (cần DEBERTA_MAX_LENGTH = 1024)")
    a = ap.parse_args()
    crit = load_criteria()
    out = OUT.with_name(OUT.name + "_quick") if a.limit else OUT
    out.mkdir(parents=True, exist_ok=True)
    test, train = load_test(), pd.read_csv(TRAIN, dtype={ID: str})
    overlap = overlap_with_train(test, train)
    print(f"Tập kiểm thử: {len(test)} bài; trùng với train: {overlap['ids']} mã, {overlap['texts']} văn bản")
    if overlap["ids"] or overlap["texts"]:
        print("Có bài trùng tập train — dừng.")
        return 1
    if a.limit:
        test = test.head(a.limit)
    preds_path = out / "preds.csv"
    meta_path = out / "scored_on.txt"
    if not a.summarize:
        scored_on = "serve_gpu" if a.serve else "local_cpu"
        if meta_path.exists() and meta_path.read_text().strip() != scored_on:
            print(f"preds.csv đã chấm bằng {meta_path.read_text().strip()} — xóa {out} nếu muốn chấm lại bằng cách khác.")
            return 1
        scorer = None
        if a.serve:
            scorer = remote_scorer()
            d = check_serve_matches_eval(scorer, crit)
            if abs(d) > SERVE_TOLERANCE:
                print(f"Lệch {d:+.4f} > {SERVE_TOLERANCE}: máy phục vụ có lẽ chưa đặt DEBERTA_MAX_LENGTH = 1024. Dừng.")
                return 1
        meta_path.write_text(scored_on)
        score_missing(test, crit, preds_path, scorer)
    scored_on = meta_path.read_text().strip() if meta_path.exists() else "unknown"
    summary = summarize(test, train, crit, preds_path, overlap, scored_on)
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    for key in ("full", "short_200w"):
        m = summary[key]
        print(f"{key:11} MCRMSE {m['mcrmse']:.4f} (KTC 95% {m['mcrmse_ci95'][0]:.4f}–{m['mcrmse_ci95'][1]:.4f}); "
              f"đoán trung bình {m['baseline_train_mean_mcrmse']:.4f}; std dự đoán/thật {m['pred_std_ratio']:.2f}")
    print(f"Đã chấm {summary['n_scored']}/{summary['n_test']} bài. Ghi {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
