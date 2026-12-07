"""Làm thử vài bài của một KC ở dòng lệnh, chấm đúng/sai (ngày 4, bước 6).

Chạy từ thư mục project:
    python scripts/try_bank.py K12            # tự trả lời 5 bài ngẫu nhiên của K12
    python scripts/try_bank.py K3 -n 3 --seed 7
    python scripts/try_bank.py K11 --auto     # không cần gõ: lần lượt trả lời đúng, sai để thử bộ chấm
Bài choose/mcq4: gõ số thứ tự phương án hoặc chữ. Bài order: gõ các số theo thứ tự, cách nhau bởi dấu cách.
"""
import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.bank.answers import right_answer, wrong_answer  # noqa: E402
from src.bank.grade import grade  # noqa: E402
from src.config import db_path  # noqa: E402
from src.db import connect  # noqa: E402

HINT = {"choose": "Chọn câu viết đúng", "mcq4": "Chọn đáp án", "fill": "Điền vào chỗ trống ___",
        "fix": "Viết lại câu cho đúng", "order": "Sắp xếp câu"}


def parse(ex: dict, raw: str):
    raw = raw.strip()
    if ex["type"] == "order":
        return [int(x) - 1 for x in raw.split()]
    if ex["options"] and raw.isdigit():
        return int(raw) - 1
    return raw


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("kc")
    ap.add_argument("-n", type=int, default=5)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--auto", action="store_true")
    a = ap.parse_args()

    con = connect(db_path())
    rows = con.execute("SELECT * FROM exercise WHERE kc = ?", (a.kc,)).fetchall()
    if not rows:
        print(f"Không có bài nào của {a.kc}")
        return 1
    rng = random.Random(a.seed)
    score = 0
    for i, r in enumerate(rng.sample(rows, min(a.n, len(rows))), 1):
        ex = dict(r)
        ex["options"] = json.loads(ex["options"]) if ex["options"] else None
        ex["answer"], src = json.loads(ex["answer"]), json.loads(ex["source"])
        print(f"\n[{i}] {a.kc} · {ex['type']} · độ khó {ex['difficulty']} · nguồn {src.get('corpus') or src.get('book')}")
        hint = HINT[ex["type"]]
        print(f"    {ex['prompt']}" if ex["prompt"].startswith(hint) or ex["type"] == "order"
              else f"    {hint}: {ex['prompt']}")
        for j, o in enumerate(ex["options"] or [], 1):
            print(f"      {j}. {o}")
        if a.auto:
            given = right_answer(ex) if i % 2 else wrong_answer(ex)
            print(f"    Trả lời (tự động, {'đúng' if i % 2 else 'sai'}): {given}")
        else:
            given = parse(ex, input("    Trả lời: "))
        ok = grade(ex, given)
        score += ok
        print(f"    -> {'ĐÚNG' if ok else 'SAI'}. Đáp án: {ex['answer']}")
    print(f"\nĐúng {score}/{min(a.n, len(rows))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
