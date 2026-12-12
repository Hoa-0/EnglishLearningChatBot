"""Đếm bài trắc nghiệm (choose, mcq4) có 0 hoặc ≥ 2 phương án được chấm đúng, theo KC.

    python scripts/count_ambiguous_mcq.py [--db bản_sao.db]

Các bài này bị bỏ khi chọn bài cho lượt luyện mở từ khung trợ lý (cờ drill.exclude_ambiguous). Planner và trang luyện
thêm hiện chưa lọc; số liệu để quyết có áp rộng hơn hay không.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import config  # noqa: E402
from src.db import connect  # noqa: E402
from src.drill import ambiguous_ids  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", help="DB (mặc định DB của ứng dụng)")
    args = ap.parse_args(argv)
    con = connect(Path(args.db) if args.db else config.db_path())
    total_mcq = total_bad = 0
    for kc, n in con.execute("SELECT kc, COUNT(*) FROM exercise WHERE type IN ('choose','mcq4') GROUP BY kc "
                             "ORDER BY CAST(substr(kc, 2) AS INTEGER)"):
        bad = len(ambiguous_ids(con, kc))
        total_mcq, total_bad = total_mcq + n, total_bad + bad
        print(f"{kc}: {n} bài trắc nghiệm, {bad} bị loại")
    print(f"Tổng: {total_mcq} bài trắc nghiệm, {total_bad} bị loại")
    return 0


if __name__ == "__main__":
    sys.exit(main())
