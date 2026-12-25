"""Chấm mô hình sửa câu trên W&I dev (MR1): ERRANT F0.5 tổng, precision/recall theo KC.

Chạy từ thư mục project:
    python scripts/eval_gec.py --pred data/processed/gec/dev_pred.jsonl     # file dự đoán từ notebook Colab
    python scripts/eval_gec.py --baseline identity    # không sửa gì: F0.5 phải = 0 (kiểm tra quy trình chấm)
    python scripts/eval_gec.py --baseline gold        # câu đáp án: F0.5 gần 1 (ERRANT tự gióng lại chỉnh sửa)
File dự đoán: mỗi dòng {"id": "A-0", "pred": "<câu đã sửa>"} theo id của data/processed/gec/dev.jsonl.
Ghi data/processed/gec/eval_<tên>.json; với --pred ghi thêm kc_precision[_detection].json. File ứng dụng dùng
(diagnosis.precision_file) chỉ chứa KC đạt điều kiện Wilson (src/diagnosis/reliability.py).
    python scripts/eval_gec.py --pred data/processed/gec/dev_pred_base.jsonl --reference-only
        # mốc so sánh (vd. Qwen gốc chưa tinh chỉnh, notebooks/qwen-gec-base.ipynb): chỉ ghi eval_<tên>.json,
        # KHÔNG ghi đè kc_precision*.json mà ứng dụng đang dùng
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.bank.m2 import apply_edits, build_connective_rule, build_errant_map, detokenize, read_m2  # noqa: E402
from src.config import load_kcs, load_settings  # noqa: E402
from src.diagnosis.evaluate import errant_edits, score_corpus  # noqa: E402
from src.diagnosis.reliability import reliable_precision, wilson_lower  # noqa: E402

RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed" / "gec"
DEV = {"A": "wi+locness/m2/A.dev.gold.bea19.m2", "B": "wi+locness/m2/B.dev.gold.bea19.m2",
       "C": "wi+locness/m2/C.dev.gold.bea19.m2"}


def precision_file(detection: bool, reference_only: bool) -> Path | None:
    """File precision theo KC mà ứng dụng đọc; None khi chỉ chấm mốc so sánh."""
    if reference_only:
        return None
    return OUT / ("kc_precision_detection.json" if detection else "kc_precision.json")


def precision_to_write(per_kc: dict[str, dict], for_app: bool, cfg: dict) -> dict[str, float]:
    """File ứng dụng dùng (diagnosis.precision_file): chỉ KC đạt điều kiện Wilson. File còn lại (bảng độ chính xác):
    mọi KC có >= diagnosis.min_support dự đoán."""
    if for_app:
        return reliable_precision(per_kc, cfg)
    support = max(1, int(cfg["diagnosis"]["min_support"]))
    return {k: c["precision"] for k, c in per_kc.items() if c["tp"] + c["fp"] >= support}


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--pred")
    g.add_argument("--baseline", choices=["identity", "gold"])
    ap.add_argument("--detection", action="store_true",
                    help="chấm mức phát hiện (chỉ so vị trí chỉnh sửa, errant_compare -ds); mặc định: mức sửa")
    ap.add_argument("--reference-only", action="store_true",
                    help="mốc so sánh: không ghi kc_precision*.json (ứng dụng giữ precision của mô hình đang dùng)")
    a = ap.parse_args()

    import errant
    annotator = errant.load("en")
    kcs = load_kcs()
    emap, rule = build_errant_map(kcs), build_connective_rule(kcs)
    preds = {}
    if a.pred:
        with open(a.pred, encoding="utf-8") as f:
            preds = {d["id"]: d["pred"] for d in map(json.loads, f) if d.get("pred") is not None}

    items, missing = [], 0
    for level, rel in DEV.items():
        for s in read_m2(RAW / rel):
            sid = f"{level}-{s.index}"
            if a.baseline == "identity":
                pred = detokenize(s.tokens)
            elif a.baseline == "gold":
                pred = detokenize(apply_edits(s.tokens, s.edits))
            elif sid in preds:
                pred = preds[sid]
            else:
                missing += 1
                continue
            items.append((s.tokens, s.edits, errant_edits(annotator, s.tokens, pred)))
    res = score_corpus(items, emap, rule, mode="detection" if a.detection else "correction")
    name = (a.baseline or Path(a.pred).stem) + ("_detection" if a.detection else "")
    res["n_sentences"], res["missing"] = len(items), missing
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"eval_{name}.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")

    o = res["overall"]
    print(f"{name}: {len(items)} câu (thiếu dự đoán {missing}) | TP {o['tp']} FP {o['fp']} FN {o['fn']} | "
          f"P {o['precision']:.3f} R {o['recall']:.3f} F0.5 {o['f05']:.3f}")
    cfg = load_settings()
    d = cfg["diagnosis"]
    usable = reliable_precision(res["per_kc"], cfg)
    print(f"\n{'KC':4} {'TP':>5} {'FP':>5} {'FN':>5} {'P':>6} {'Wilson':>6} {'R':>6} {'F0.5':>6}  dùng được "
          f"(>= {d['min_support']} dự đoán, cận dưới Wilson >= {d['min_wilson_lower']})")
    for k in sorted(res["per_kc"], key=lambda k: int(k[1:])):
        c = res["per_kc"][k]
        lo = wilson_lower(c["tp"], c["tp"] + c["fp"], float(d["wilson_z"]))
        print(f"{k:4} {c['tp']:5} {c['fp']:5} {c['fn']:5} {c['precision']:6.3f} {lo:6.3f} {c['recall']:6.3f} "
              f"{c['f05']:6.3f}  {'có' if k in usable else 'không'}")
    target = precision_file(a.detection, a.reference_only)
    if a.pred and target is not None:
        prec = precision_to_write(res["per_kc"], target == ROOT / d["precision_file"], cfg)
        target.write_text(json.dumps(prec, indent=1), encoding="utf-8")
        print(f"\nĐã ghi {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
