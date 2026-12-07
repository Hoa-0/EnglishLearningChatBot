"""Tạo DB SQLite và nạp KC + đồ thị (và chuyển mastery cho KC tách ra, MR3). Chạy từ thư mục project:  python scripts/init_db.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.config import db_path, load_edges, load_kcs  # noqa: E402
from src.db import connect, create_schema, load_graph, migrate_split_mastery  # noqa: E402
from src.kc.graph import SkillGraph  # noqa: E402


def main() -> int:
    kcs, edges = load_kcs(), load_edges()
    errors = SkillGraph(kcs, edges).validate()
    if errors:
        print("Đồ thị không hợp lệ:")
        for e in errors:
            print("  -", e)
        return 1

    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = connect(path)
    create_schema(con)
    load_graph(con, kcs, edges)
    moved = migrate_split_mastery(con, kcs)          # MR3: người dùng cũ nhận mastery cho KC tách ra
    if moved:
        print(f"Chuyển mastery sang KC tách ra: {moved} dòng")
    n_kc = con.execute("SELECT COUNT(*) FROM kc").fetchone()[0]
    n_edge = con.execute("SELECT COUNT(*) FROM kc_edge").fetchone()[0]
    con.close()
    print(f"OK: {path}  |  kc = {n_kc}, kc_edge = {n_edge}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
