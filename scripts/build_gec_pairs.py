"""Dữ liệu cho notebook huấn luyện Qwen sửa câu (MR1) -> data/processed/gec/.

Chạy từ thư mục project:  python scripts/build_gec_pairs.py
    train.jsonl  {"src", "tgt", "source"}: W&I A/B/C train + FCE train, mọi chỉnh sửa của người gán 0
                 (bỏ câu có UNK; giữ câu không lỗi để mô hình học không sửa câu đúng)
    dev.jsonl    {"id", "src"}: W&I A/B/C dev (bỏ LOCNESS N — người bản ngữ), để Colab sinh dự đoán;
                 chấm bằng scripts/eval_gec.py trên máy với nhãn gốc trong M2
Tải hai file này lên Drive (thư mục ghi trong notebook). Dữ liệu Cambridge: chỉ Colab/Drive của người dùng.
"""
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.bank.m2 import detokenize, read_m2  # noqa: E402
from src.diagnosis.pairs import sentence_pair  # noqa: E402

RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed" / "gec"
TRAIN = {"wi_A": "wi+locness/m2/A.train.gold.bea19.m2", "wi_B": "wi+locness/m2/B.train.gold.bea19.m2",
         "wi_C": "wi+locness/m2/C.train.gold.bea19.m2", "fce": "fce/m2/fce.train.gold.bea19.m2"}
DEV = {"A": "wi+locness/m2/A.dev.gold.bea19.m2", "B": "wi+locness/m2/B.dev.gold.bea19.m2",
       "C": "wi+locness/m2/C.dev.gold.bea19.m2"}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    stats = Counter()
    with open(OUT / "train.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for name, rel in TRAIN.items():
            for s in read_m2(RAW / rel):
                pair = sentence_pair(s)
                if pair is None:
                    stats[f"{name} bỏ (UNK)"] += 1
                    continue
                src, tgt = pair
                stats[f"{name} {'có lỗi' if src != tgt else 'không lỗi'}"] += 1
                f.write(json.dumps({"src": src, "tgt": tgt, "source": name}, ensure_ascii=False) + "\n")
    n_dev = 0
    with open(OUT / "dev.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for level, rel in DEV.items():
            for s in read_m2(RAW / rel):
                f.write(json.dumps({"id": f"{level}-{s.index}", "src": detokenize(s.tokens)}, ensure_ascii=False) + "\n")
                n_dev += 1
    for k, v in sorted(stats.items()):
        print(f"  {k:24} {v:6}")
    print(f"  dev (W&I A/B/C)          {n_dev:6}")
    print(f"Đã ghi {OUT / 'train.jsonl'} và {OUT / 'dev.jsonl'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
