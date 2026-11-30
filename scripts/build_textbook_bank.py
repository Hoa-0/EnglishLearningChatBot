"""Sinh bài tập từ giáo trình -> data/processed/exercises_textbook.jsonl (ngày 4).

Chạy từ thư mục project:  python scripts/build_textbook_bank.py
Đầu vào trong data/curated/:
    model_paragraphs*.yaml  đoạn văn mẫu -> K12 (sắp xếp câu) và K11 (che từ nối)
    các file *.yaml khác    bài chọn tay (định dạng trong data/curated/README.md)
Độ khó tính theo nguồn (settings.yaml: bank.textbook.difficulty).
"""
import json
import random
import sys
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.bank.m2 import build_connective_rule  # noqa: E402
from src.bank.textbook import connective_cloze, difficulty_for, order_exercise, validate_item  # noqa: E402
from src.config import load_kcs, load_settings  # noqa: E402

CURATED = ROOT / "data" / "curated"
PARAGRAPH_GLOB = "model_paragraphs*.yaml"   # mỗi nguồn một file đoạn mẫu
OUT = ROOT / "data" / "processed" / "exercises_textbook.jsonl"
K12 = "K12"


def main() -> int:
    bank_cfg = load_settings()["bank"]
    cfg = bank_cfg["textbook"]
    rule = build_connective_rule(load_kcs())
    rng = random.Random(bank_cfg["seed"])
    items, errors = [], []

    for path in sorted(CURATED.glob("*.yaml")):
        if path.match(PARAGRAPH_GLOB):
            continue
        for i, it in enumerate(yaml.safe_load(path.read_text(encoding="utf-8")) or []):
            errs = validate_item(it)
            if errs:
                errors.append(f"{path.name} #{i}: {'; '.join(errs)}")
                continue
            src = it["source"]
            items.append({"kc": it["kc"], "type": it["type"], "prompt": it["prompt"],
                          "options": it.get("options"), "answer": it["answer"],
                          "difficulty": difficulty_for(src, cfg), "cefr": it.get("cefr"), "source": src})
        print(f"  {path.name:40} {len(items):5} bài (cộng dồn)")
    if errors:
        print("Bài nhập tay không hợp lệ:")
        for e in errors:
            print("  -", e)
        return 1

    paragraphs = [p for f in sorted(CURATED.glob(PARAGRAPH_GLOB))
                  for p in yaml.safe_load(f.read_text(encoding="utf-8")) or []]
    n_order = n_cloze = 0
    for p in paragraphs:
        src = dict(p["source"], paragraph=p["id"])
        diff = difficulty_for(src, cfg)
        e = order_exercise(p["text"], src, diff, rng, cfg, kc=K12)
        if e:
            items.append(e)
            n_order += 1
        cloze = connective_cloze(p["text"], src, diff, rng, rule)
        items.extend(cloze)
        n_cloze += len(cloze)
    print(f"  {PARAGRAPH_GLOB:40} {len(paragraphs)} đoạn -> {n_order} bài K12, {n_cloze} bài K11")

    seen, uniq = set(), []
    for e in items:
        key = (e["kc"], e["type"], e["prompt"], json.dumps(e["answer"], ensure_ascii=False))
        if key not in seen:
            seen.add(key)
            uniq.append(e)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        for e in uniq:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")

    print(f"\nBỏ {len(items) - len(uniq)} bài trùng. Ghi {len(uniq)} bài vào {OUT}")
    for (kc, book), n in sorted(Counter((e["kc"], e["source"]["book"]) for e in uniq).items(),
                                key=lambda x: (int(x[0][0][1:]), x[0][1])):
        print(f"  {kc:4} {book:22} {n:4}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
