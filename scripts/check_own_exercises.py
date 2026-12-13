"""Lấy mẫu bài tập sinh từ lỗi cá nhân để kiểm tay (tiêu chí: 50 bài từ 20 bài viết, ≥ 90% hợp lệ).

    python scripts/check_own_exercises.py [--n-essays 20] [--sample 50] [--seed 0] [--serve]
    # chấm cột valid (1/0, ghi chú ở note) trong .local/own_exercise_check/sample.csv, rồi:
    python scripts/check_own_exercises.py --summarize

Đọc bài W&I dev trong data/raw (chỉ đọc). Mặc định dùng chỉnh sửa vàng W&I (đo riêng bộ sinh bài, không cần máy phục vụ);
--serve dùng chỉnh sửa của Qwen qua máy phục vụ (đo cả lỗi của mô hình). Sinh như ứng dụng (variants_from_essay +
make_exercises), không ghi DB. Kết quả là dữ liệu dẫn xuất Cambridge nên chỉ ghi vào .local/.
"""
import argparse
import csv
import importlib.util
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.bank.errant_bank import make_exercises  # noqa: E402
from src.personal.own_exercises import variants_from_essay  # noqa: E402

OUT_DIR = ROOT / ".local" / "own_exercise_check"
FIELDS = ["essay", "kc", "type", "prompt", "options", "answer", "valid", "note"]


def sample(essays: list[dict], precision: dict[str, float], min_precision: float, clean_cfg: dict,
           n_sample: int, seed: int) -> list[dict]:
    """essays: [{"id", "text", "diag"}] → tối đa n_sample bài (rải đều theo bài viết, seed cố định)."""
    items = []
    for e in essays:
        for idx, v in variants_from_essay(e["text"], e["diag"], precision, min_precision, clean_cfg):
            for ex in make_exercises(v, {"corpus": "own", "file": None, "essay_id": e["id"]}, 0.5,
                                     random.Random(f"own:{e['id']}:{idx}")):
                items.append({"essay": e["id"], "kc": ex["kc"], "type": ex["type"], "prompt": ex["prompt"],
                              "options": " || ".join(ex["options"]) if ex["options"] else "", "answer": ex["answer"]})
    if len(items) <= n_sample:
        return items
    return random.Random(seed).sample(items, n_sample)


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({**{k: "" for k in FIELDS}, **r})


def summarize(path: Path) -> dict:
    with open(path, encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r["valid"].strip() in ("0", "1")]
    by = defaultdict(lambda: {"n": 0, "valid": 0})
    for r in rows:
        by[r["kc"]]["n"] += 1
        by[r["kc"]]["valid"] += int(r["valid"])
    valid = sum(int(r["valid"]) for r in rows)
    return {"n": len(rows), "valid": valid, "rate": valid / len(rows) if rows else 0.0,
            "by_kc": dict(sorted(by.items(), key=lambda kv: int(kv[0][1:])))}


def _highlights():
    spec = importlib.util.spec_from_file_location("check_error_highlights", ROOT / "scripts" / "check_error_highlights.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n-essays", type=int, default=20)
    ap.add_argument("--sample", type=int, default=50)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--serve", action="store_true", help="chỉnh sửa của Qwen qua máy phục vụ thay vì chỉnh sửa vàng")
    ap.add_argument("--summarize", action="store_true", help="tổng hợp file đã chấm tay")
    a = ap.parse_args(argv)
    if a.summarize:
        s = summarize(OUT_DIR / "sample.csv")
        (OUT_DIR / "summary.json").write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Hợp lệ {s['valid']}/{s['n']} = {s['rate']:.1%} → {OUT_DIR / 'summary.json'}")
        return 0
    from src.config import load_env, load_settings
    from src.diagnosis.service import diagnose_essay, kc_precision, serve_from_config, serve_health_problem
    cfg = load_settings()
    hl = _highlights()
    corrector = None
    if a.serve:
        load_env()
        serve = serve_from_config(cfg)
        if serve is None:
            raise SystemExit("--serve cần TLCN_SERVE_URL (máy phục vụ)")
        problem = serve_health_problem(serve, need=("qwen",))
        if problem:
            raise SystemExit(problem)
        corrector = serve.corrector
    essays = []
    for d in hl.load_dev(a.n_essays, a.seed):
        diag = (diagnose_essay(d["text"], hl._dummy_scores(), corrector, cfg) if corrector
                else hl._gold_diag(d["text"], d["gold"]))
        essays.append({"id": d["id"], "text": d["text"], "diag": diag})
    rows = sample(essays, kc_precision(cfg), cfg["personal"]["own_errors"]["min_precision"], cfg["bank"],
                  a.sample, a.seed)
    write_csv(rows, OUT_DIR / "sample.csv")
    print(f"{len(essays)} bài viết → {len(rows)} bài mẫu ({dict(Counter(r['kc'] for r in rows))}) → "
          f"{OUT_DIR / 'sample.csv'}. Chấm cột valid rồi chạy --summarize.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
