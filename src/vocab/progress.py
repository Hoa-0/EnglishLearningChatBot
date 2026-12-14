"""Tổng hợp từ vựng cho trang Tiến bộ: số nhóm đã vững theo cấp, số thẻ theo hộp."""
import sqlite3

from src.vocab import cards
from src.vocab.groups import build_groups
from src.vocab.session import get_group_mastery


def vocab_progress(con: sqlite3.Connection, user_id: str, settings: dict) -> dict:
    cfg, theta = settings["vocab"], settings["mastery"]["theta"]
    groups = build_groups(con, int(cfg["group_size"]), cfg["levels"])
    m = get_group_mastery(con, user_id)
    levels = [{"level": lv, "groups": sum(1 for g in groups if g["level"] == lv),
               "mastered": sum(1 for g in groups if g["level"] == lv and m.get(g["id"], 0) >= theta)}
              for lv in cfg["levels"]]
    boxes = {str(b): n for b, n in cards.box_counts(con, user_id).items()}
    return {"levels": levels, "boxes": boxes, "cards": sum(boxes.values())}
