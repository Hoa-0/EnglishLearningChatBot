"""Nạp câu hỏi đọc hiểu đã sinh (reading.questions_file) vào DB: chỉ câu qua kiểm tra tự trả lời.

    python scripts/load_reading_questions.py [--db data/demo.db]
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import config  # noqa: E402
from src.db import connect, create_schema  # noqa: E402
from src.reading.store import load_questions  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", help="DB (mặc định DB của ứng dụng)")
    a = ap.parse_args(argv)
    db = Path(a.db) if a.db else config.db_path()
    if not db.exists():
        print(f"Không thấy DB {db}.")
        return 1
    con = connect(db)
    create_schema(con)
    res = load_questions(con)
    con.close()
    print(f"DB {db}: {res['passages']} bài có câu hỏi, {res['questions']} câu; theo cấp {res['by_level']}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
