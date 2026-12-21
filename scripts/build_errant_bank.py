"""Sinh bài sửa lỗi (choose / fix) từ M2 của W&I và FCE.

Chạy từ thư mục project:  python scripts/build_errant_bank.py
Ghi vào data/processed/:
    exercises_errant.jsonl        mỗi dòng một bài tập (cột khớp bảng `exercise`)
    exercises_errant_counts.csv   số câu một lỗi theo KC × nguồn/cấp
    exercises_errant_sample30.md  30 câu ngẫu nhiên để kiểm tay
    exercises_errant_relabel_sample30.md  30 câu lỗi từ nối được gán lại sang K11
"""
import csv
import json
import random
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.bank.errant_bank import align_essays, dedupe, difficulty_for, is_clean, make_exercises  # noqa: E402
from src.bank.m2 import build_connective_rule, build_errant_map, read_m2, single_error_variants  # noqa: E402
from src.config import load_kcs, load_settings  # noqa: E402

RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed"

# (kho, cấp, file JSON, file M2, CEFR mặc định nếu JSON không có)
CORPORA = [
    ("wi", "A", "wi+locness/json/A.train.json", "wi+locness/m2/A.train.gold.bea19.m2", None),
    ("wi", "B", "wi+locness/json/B.train.json", "wi+locness/m2/B.train.gold.bea19.m2", None),
    ("wi", "C", "wi+locness/json/C.train.json", "wi+locness/m2/C.train.gold.bea19.m2", None),
    ("fce", None, "fce/json/fce.train.json", "fce/m2/fce.train.gold.bea19.m2", "B2"),
]


def column(corpus: str, level: str | None) -> str:
    return f"W&I {level}" if level else corpus.upper()


def collect(cfg: dict, errant_map: dict, connective_rule) -> tuple[list, Counter]:
    items, stats = [], Counter()
    for corpus, level, json_rel, m2_rel, default_cefr in CORPORA:
        with open(RAW / json_rel, encoding="utf-8") as f:
            essays = [json.loads(line) for line in f]
        sents = read_m2(RAW / m2_rel)
        essay_of = align_essays([s.tokens for s in sents], [e["text"] for e in essays])
        for s, ei in zip(sents, essay_of):
            essay = essays[ei]
            meta = {"corpus": corpus, "level": level, "file": Path(m2_rel).name,
                    "essay_id": essay["id"], "cefr": (essay.get("cefr") or default_cefr)[:2]}
            for v in single_error_variants(s, errant_map, connective_rule):
                stats["câu một lỗi"] += 1
                if not (is_clean(v.wrong, cfg) and is_clean(v.correct, cfg)):
                    stats["bị lọc (độ dài / ký tự lạ)"] += 1
                    continue
                items.append((v, meta))
        print(f"  {column(corpus, level):6} {len(essays):5} bài, {len(sents):6} câu")
    return items, stats


def write_sample(path: Path, title: str, items: list, seed: int, n: int = 30) -> None:
    sample = random.Random(seed).sample(items, min(n, len(items)))
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"# Kiểm tay: {title} (seed {seed})\n\n")
        f.write("Đánh dấu: đúng KC? câu sai còn đúng một lỗi? đáp án đúng?\n\n")
        for i, (v, m) in enumerate(sample, 1):
            tag = f" → gán lại ({v.relabel})" if v.relabel else ""
            f.write(f"{i}. **{v.kc}** `{v.etype}`{tag} · {m['corpus']} {m['essay_id']} câu {v.sentence_index}\n"
                    f"   - Sai: {v.wrong}\n   - Đúng: {v.correct}\n   - [ ] Đạt\n\n")


def main() -> int:
    cfg = load_settings()["bank"]
    kcs = [k["code"] for k in load_kcs()]
    errant_map = build_errant_map(load_kcs())
    connective_rule = build_connective_rule(load_kcs())

    print("Đọc M2 và dò câu vào bài viết gốc...")
    items, stats = collect(cfg, errant_map, connective_rule)
    kept = dedupe(items)
    stats["bị bỏ vì trùng"] = len(items) - len(kept)
    stats["giữ lại"] = len(kept)
    stats["trong đó gán lại sang KC từ nối"] = sum(1 for v, _ in kept if v.relabel == "connective")
    stats["trong đó \"to\" trước động từ gán lại sang to-V"] = sum(1 for v, _ in kept if v.relabel == "to_infinitive")
    stats["trong đó \"to\" trước động từ gán lại sang giới từ"] = sum(1 for v, _ in kept if v.relabel == "dependent_preposition")

    rng = random.Random(cfg["seed"])
    OUT.mkdir(parents=True, exist_ok=True)
    n_ex = 0
    with open(OUT / "exercises_errant.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for v, meta in kept:
            diff = difficulty_for(meta["corpus"], meta["level"], cfg)
            for ex in make_exercises(v, meta, diff, rng):
                f.write(json.dumps(ex, ensure_ascii=False) + "\n")
                n_ex += 1

    # Bảng KC × nguồn/cấp (đếm câu một lỗi; mỗi câu sinh 2 bài)
    cols = [column(c, lv) for c, lv, *_ in CORPORA]
    counts = Counter((v.kc, column(m["corpus"], m["level"])) for v, m in kept)
    with open(OUT / "exercises_errant_counts.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["kc", *cols, "total"])
        for k in kcs:
            row = [counts[(k, c)] for c in cols]
            w.writerow([k, *row, sum(row)])

    # Mẫu ngẫu nhiên để kiểm tay: toàn kho, và riêng nhóm được gán lại sang KC từ nối
    write_sample(OUT / "exercises_errant_sample30.md", "30 câu ngẫu nhiên", kept, cfg["seed"])
    write_sample(OUT / "exercises_errant_relabel_sample30.md", "30 câu gán lại sang KC từ nối",
                 [(v, m) for v, m in kept if v.relabel == "connective"], cfg["seed"])

    print("\nThống kê:")
    for k, n in stats.items():
        print(f"  {k}: {n}")
    print(f"  số bài tập (choose + fix): {n_ex}")
    print("\nSố câu một lỗi theo KC × nguồn:")
    print("  KC   " + " ".join(f"{c:>6}" for c in cols) + "  tổng")
    for k in kcs:
        row = [counts[(k, c)] for c in cols]
        print(f"  {k:4} " + " ".join(f"{n:6}" for n in row) + f"  {sum(row):5}")
    print(f"\nĐã ghi vào {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
