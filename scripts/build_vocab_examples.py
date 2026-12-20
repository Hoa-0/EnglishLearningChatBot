"""Dựng câu ví dụ cho bài điền từ (bảng vocab_example) từ bài đọc của kho tri thức.

    python scripts/build_vocab_examples.py [--db data/demo.db]

build_kb.py cũng gọi bước này sau khi dựng lại kho. Câu ví dụ là nội dung (OneStopEnglish, CC BY-SA 4.0),
không phải dữ liệu người học.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import config  # noqa: E402
from src.db import connect, create_schema  # noqa: E402
from src.vocab.examples import build_examples  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", help="đường dẫn DB (mặc định DB của ứng dụng)")
    a = ap.parse_args(argv)
    db = Path(a.db) if a.db else config.db_path()
    if not db.exists():
        print(f"Không thấy DB {db}.")
        return 1
    con = connect(db)
    create_schema(con)
    cov = build_examples(con, config.load_settings())
    n = con.execute("SELECT COUNT(*) FROM vocab_example").fetchone()[0]
    con.close()
    print(f"DB {db}: {n} câu ví dụ.")
    for lv, (have, total) in cov.items():
        print(f"  {lv}: {have}/{total} từ có câu ({have / total:.0%})" if total else f"  {lv}: 0 từ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
