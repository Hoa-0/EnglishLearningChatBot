"""Đánh giá truy xuất kho tri thức: recall@k trên 50 câu hỏi tiếng Việt soạn trước (data/curated/kb_eval_questions.yaml).

    python scripts/eval_kb_search.py --confirmed [--db bản_sao.db] [--skip-group vocab_vi_en]

--confirmed: xác nhận người dùng đã chốt bộ câu hỏi (không sửa câu hỏi sau khi đã đo). Đo bằng `search()` mặc định,
không lọc, trên chỉ mục có đủ 14 thẻ ngữ pháp (kể cả thẻ đang ẩn). --skip-group vocab_vi_en khi chưa dịch nghĩa
tiếng Việt (câu hỏi Việt → Anh cần nghĩa tiếng Việt). Ghi data/processed/kb/search_eval.json.
"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Callable

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

QUESTIONS = ROOT / "data" / "curated" / "kb_eval_questions.yaml"


def recall_at_k(questions: list[dict], search: Callable[[str], list[str]], k: int) -> dict:
    hits, groups, misses = 0, defaultdict(lambda: [0, 0]), []
    for q in questions:
        got = search(q["q"])[:k]
        ok = any(r in got for r in q["relevant"])
        hits += ok
        groups[q["group"]][0] += 1
        groups[q["group"]][1] += ok
        if not ok:
            misses.append({"q": q["q"], "relevant": q["relevant"], "got": got})
    n = len(questions)
    return {"n": n, "recall": hits / n if n else None,
            "by_group": {g: {"n": a, "recall": b / a} for g, (a, b) in groups.items()}, "misses": misses}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--confirmed", action="store_true", help="người dùng đã chốt bộ câu hỏi")
    ap.add_argument("--db", help="DB đã chạy build_kb.py (mặc định DB của ứng dụng)")
    ap.add_argument("--skip-group", action="append", default=[], help="bỏ một nhóm câu hỏi (vd vocab_vi_en)")
    args = ap.parse_args(argv)
    if not args.confirmed:
        print("Chỉ chạy sau khi người dùng đã chốt bộ câu hỏi trong data/curated/kb_eval_questions.yaml "
              "(thêm --confirmed). Không sửa câu hỏi sau khi đã đo.")
        return 2

    from src import config
    from src.db import connect
    from src.kb.search import build_index
    settings = config.load_settings()
    db = Path(args.db) if args.db else config.db_path()
    if not db.exists():
        print(f"Không thấy DB {db}.")
        return 1
    con = connect(db)
    index = build_index(con, settings, include_unreviewed=True)
    if not index.n:
        print("Kho tri thức rỗng: chạy python scripts/build_kb.py trước.")
        return 1
    questions = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))
    kept = [q for q in questions if q["group"] not in args.skip_group]
    k = settings["kb"]["eval_k"]
    result = recall_at_k(kept, lambda q: [h.id for h in index.search(q, k=k)], k)
    result.update({"k": k, "skipped_groups": args.skip_group, "n_total": len(questions), "db": str(db)})
    out = ROOT / settings["kb"]["processed_dir"] / "search_eval.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"recall@{k} = {result['recall']:.3f} trên {result['n']}/{len(questions)} câu"
          + (f" (bỏ nhóm {', '.join(args.skip_group)})" if args.skip_group else ""))
    for g, v in sorted(result["by_group"].items()):
        print(f"  {g}: {v['recall']:.3f} (n = {v['n']})")
    print(f"Ghi {out.relative_to(ROOT)}; câu trượt nằm trong trường misses.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
