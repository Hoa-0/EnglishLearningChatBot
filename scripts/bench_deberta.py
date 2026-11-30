"""Đo thời gian chấm một bài 250 từ trên CPU và thử lượng tử hóa động (ngày 2, bước 5).

Chạy từ thư mục project:  python scripts/bench_deberta.py
Dùng 20 bài eval đầu tiên, cắt còn 250 từ đầu; chấm từng bài một như ứng dụng.
Lượng tử hóa chỉ nên giữ nếu điểm lệch so với bản float32 <= QUANT_MAX_DIFF.
"""
import copy
import statistics
import sys
import time
from pathlib import Path

import pandas as pd
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config import load_settings  # noqa: E402
from src.scoring.model import Scorer, get_scorer  # noqa: E402

ELLIPSE = ROOT / "data" / "raw" / "ellipse" / "ELLIPSE_Final_github_train.csv"
N_ESSAYS, WORDS = 20, 250
LIMIT_S = 3.0              # tiêu chí "Hoàn thành khi": <= 3 giây cho bài 250 từ
QUANT_MAX_DIFF = 0.05


def timed(scorer: Scorer, texts: list[str]) -> tuple[list[dict], list[float]]:
    scorer.score(texts[0])                              # khởi động
    out, secs = [], []
    for t in texts:
        t0 = time.perf_counter()
        out.append(scorer.score(t))
        secs.append(time.perf_counter() - t0)
    return out, secs


def report(name: str, secs: list[float]) -> None:
    print(f"  {name:32} trung vị {statistics.median(secs):.2f} s | chậm nhất {max(secs):.2f} s")


def main() -> int:
    model_dir = ROOT / load_settings()["scoring"]["model_dir"]
    ids = pd.read_csv(model_dir / "eval_ids.csv", dtype=str)["text_id"].tolist()[:N_ESSAYS]
    df = pd.read_csv(ELLIPSE, dtype={"text_id_kaggle": str})
    df.index = df["text_id_kaggle"].str.lstrip("0")    # ELLIPSE mất số 0 đầu ở mã toàn chữ số
    texts = [" ".join(df.loc[i.lstrip("0"), "full_text"].split()[:WORDS]) for i in ids]

    base = get_scorer()
    default_threads = torch.get_num_threads()
    n_tok = [len(base.tokenizer(t)["input_ids"]) for t in texts]
    print(f"{N_ESSAYS} bài {WORDS} từ: {min(n_tok)}–{max(n_tok)} token | torch {torch.__version__}, "
          f"{default_threads} luồng mặc định")

    ref, secs = timed(base, texts)
    report(f"float32, {default_threads} luồng", secs)
    for n in (1, 2):
        torch.set_num_threads(n)
        _, s = timed(base, texts)
        report(f"float32, {n} luồng", s)
    torch.set_num_threads(default_threads)

    qmodel = torch.ao.quantization.quantize_dynamic(copy.deepcopy(base.model), {torch.nn.Linear}, dtype=torch.qint8)
    q = Scorer(qmodel, base.tokenizer, base.expected, base.max_length, base.goal_thresholds)
    qout, qsecs = timed(q, texts)
    report("lượng tử hóa động int8", qsecs)
    diff = max(abs(a[c] - b[c]) for a, b in zip(ref, qout) for c in base.expected)
    keep = diff <= QUANT_MAX_DIFF and statistics.median(qsecs) < statistics.median(secs)
    print(f"  lệch điểm int8 so với float32: tối đa {diff:.3f} -> {'giữ' if keep else 'không giữ'} "
          f"(ngưỡng {QUANT_MAX_DIFF})")

    ok = max(secs) <= LIMIT_S
    print(f"\nfloat32 mặc định, bài chậm nhất {max(secs):.2f} s -> {'ĐẠT' if ok else 'CHƯA ĐẠT'} (<= {LIMIT_S} s)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
