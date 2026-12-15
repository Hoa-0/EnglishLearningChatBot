"""Xóa mọi dữ liệu của một số hồ sơ (bài viết, chẩn đoán, lần làm, mastery, lộ trình, luyện thêm, chat, cá nhân hóa,
bài từ lỗi cá nhân, hội thoại đóng vai và mức Giao tiếp, hồ sơ). Không đụng kho bài chung.

    python scripts/purge_users.py --db data/app.db --users Thành Trung          # chỉ in số dòng sẽ xóa
    python scripts/purge_users.py --db data/app.db --users Thành Trung --yes    # xóa (một giao dịch)
Nên sao lưu DB trước khi chạy với --yes.
"""
import argparse
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.db import connect, create_schema  # noqa: E402

# thứ tự xóa theo khóa ngoại: chat -> essay/exercise; attempt -> path, drill; essay.path_id -> path
_SQL = {
    "chat": "FROM chat WHERE user_id IN ({q})",
    "chat_session": "FROM chat_session WHERE user_id IN ({q})",
    "chat_memory": "FROM chat_memory WHERE user_id IN ({q})",
    "attempt": "FROM attempt WHERE user_id IN ({q})",
    "quiz": "FROM quiz WHERE user_id IN ({q})",
    "learner_profile": "FROM learner_profile WHERE user_id IN ({q})",
    "error_log": "FROM error_log WHERE user_id IN ({q})",
    "review_box": "FROM review_box WHERE user_id IN ({q})",
    "mastery_history": "FROM mastery_history WHERE user_id IN ({q})",
    "vocab_attempt": "FROM vocab_attempt WHERE user_id IN ({q})",
    "reading_attempt": "FROM reading_attempt WHERE user_id IN ({q})",
    "reading_mastery": "FROM reading_mastery WHERE user_id IN ({q})",
    "vocab_session": "FROM vocab_session WHERE user_id IN ({q})",
    "talk_goal_result": "FROM talk_goal_result WHERE user_id IN ({q})",
    "talk_mastery": "FROM talk_mastery WHERE user_id IN ({q})",
    "roleplay_turn": "FROM roleplay_turn WHERE session_id IN (SELECT id FROM roleplay_session WHERE user_id IN ({q}))",
    "roleplay_session": "FROM roleplay_session WHERE user_id IN ({q})",
    "vocab_card": "FROM vocab_card WHERE user_id IN ({q})",
    "vocab_mastery": "FROM vocab_mastery WHERE user_id IN ({q})",
    "exercise": "FROM exercise WHERE owner_user_id IN ({q})",              # bài từ lỗi cá nhân (sau attempt, quiz)
    "drill": "FROM drill WHERE user_id IN ({q})",
    "edit_decision": "FROM edit_decision WHERE essay_id IN (SELECT id FROM essay WHERE user_id IN ({q}))",
    "essay_diag": "FROM essay_diag WHERE essay_id IN (SELECT id FROM essay WHERE user_id IN ({q}))",
    "essay": "FROM essay WHERE user_id IN ({q})",
    "mastery": "FROM mastery WHERE user_id IN ({q})",
    "path": "FROM path WHERE user_id IN ({q})",
    "profile": "FROM profile WHERE user_id IN ({q})",
}


def count(con: sqlite3.Connection, users: list[str]) -> dict[str, int]:
    q = ",".join("?" * len(users))
    return {t: con.execute(f"SELECT COUNT(*) {sql.format(q=q)}", users).fetchone()[0] for t, sql in _SQL.items()}


def purge(con: sqlite3.Connection, users: list[str]) -> dict[str, int]:
    q = ",".join("?" * len(users))
    out = {}
    with con:
        for t, sql in _SQL.items():
            out[t] = con.execute(f"DELETE {sql.format(q=q)}", users).rowcount
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", required=True)
    ap.add_argument("--users", nargs="+", required=True)
    ap.add_argument("--yes", action="store_true", help="xóa thật (không có thì chỉ in)")
    a = ap.parse_args(argv)
    if not Path(a.db).exists():
        print(f"Không tìm thấy DB {a.db}")
        return 1
    con = connect(a.db)
    create_schema(con)
    n = count(con, a.users)
    print(f"Hồ sơ: {', '.join(a.users)}")
    for t, k in n.items():
        print(f"  {t:<11} {k}")
    if not a.yes:
        print("Chưa xóa gì. Thêm --yes để xóa.")
        return 0
    done = purge(con, a.users)
    print(f"Đã xóa {sum(done.values())} dòng.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
