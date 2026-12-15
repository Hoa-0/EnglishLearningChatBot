"""Trang chủ theo kỹ năng: "Hôm nay nên làm" — tối đa grammar_points.today_max việc, theo thứ tự ưu tiên:
kiểm tra đầu vào (đã viết bài mà chưa làm) → ôn kỹ năng đến hạn → ôn từ đến hạn → luyện điểm ngữ pháp yếu nhất
→ học tiếp nhóm từ đang dở. Chặng viết không có ở đây: trang chủ đã có thẻ "Tiếp tục" riêng.
Chưa viết bài: chỉ "viết bài đầu tiên" (và ôn từ nếu có)."""
import sqlite3

from src.bkt.store import get_mastery
from src.config import load_kcs
from src.grammar.points import load_points
from src.grammar.stats import point_stats
from src.personal import profile, review
from src.vocab import cards
from src.vocab.groups import build_groups
from src.vocab.session import correct_words, get_group_mastery, group_status


def _label(kc: str) -> str:
    return next((k.get("label_vi") or k["name"] for k in load_kcs() if k["code"] == kc), kc)


def weakest_point(con: sqlite3.Connection, user_id: str, settings: dict) -> dict | None:
    gp = settings["grammar_points"]
    pts = {p["id"]: p for p in load_points()["points"]}
    counts = dict(con.execute("SELECT point, COUNT(*) FROM exercise_point GROUP BY point").fetchall())
    stats = point_stats(con, user_id, int(gp["recent"]))
    tried = [(st["recent_correct"] / st["recent_n"], pid) for pid, st in stats.items()
             if pid in pts and st["n"] >= int(gp["min_attempts"]) and counts.get(pid)]
    if tried:
        return pts[min(tried)[1]]
    mastery = get_mastery(con, user_id)
    for kc in sorted((k for k in gp["kcs"] if k in mastery), key=lambda k: (mastery[k], k)):
        cands = [p for p in pts.values() if p["kc"] == kc and counts.get(p["id"])]
        if cands:
            return max(cands, key=lambda p: (counts[p["id"]], p["id"]))
    return None


def today_items(con: sqlite3.Connection, user_id: str, settings: dict) -> list[dict]:
    words_due = cards.count_due(con, user_id)
    words = {"kind": "words", "title": "Ôn từ vựng", "detail": f"{words_due} từ đến hạn ôn hôm nay.",
             "to": "/words/review"} if words_due else None
    if not con.execute("SELECT 1 FROM essay WHERE user_id = ? LIMIT 1", (user_id,)).fetchone():
        first = {"kind": "first_essay", "title": "Viết bài đầu tiên",
                 "detail": "Một đoạn 150–250 từ để biết bạn cần luyện kỹ năng nào.", "to": "/onboarding/write"}
        return [x for x in (first, words) if x]
    items = []
    if profile.placement_state(con, user_id) != "done":
        items.append({"kind": "placement", "title": "Làm bài kiểm tra đầu vào",
                      "detail": "16 câu ngắn để chọn bài vừa sức.", "to": "/placement"})
    due = review.due_kcs(con, user_id, int(settings["personal"]["review"]["max_kcs"]))
    if due:
        items.append({"kind": "review", "title": "Ôn tập kỹ năng",
                      "detail": ", ".join(_label(k) for k in due) + ".", "to": "/review"})
    if words:
        items.append(words)
    p = weakest_point(con, user_id, settings)
    if p:
        items.append({"kind": "grammar_point", "title": f"Luyện ngữ pháp: {p['name_vi']}",
                      "detail": f"Thuộc kỹ năng {_label(p['kc']).lower()}.", "to": f"/grammar/point/{p['id']}"})
    v = settings["vocab"]
    m = get_group_mastery(con, user_id)
    if m:
        ok = correct_words(con, user_id)
        open_ = [(m[g["id"]], g) for g in build_groups(con, int(v["group_size"]), v["levels"])
                 if g["id"] in m and not group_status(con, user_id, g, settings, m, ok)["mastered"]]
        if open_:
            g = min(open_, key=lambda x: (x[0], x[1]["id"]))[1]
            items.append({"kind": "vocab_group", "title": f"Học tiếp {g['label']}",
                          "detail": "Nhóm từ bạn đang học dở.", "to": f"/words/{g['id']}"})
    return items[:int(settings["grammar_points"]["today_max"])]
