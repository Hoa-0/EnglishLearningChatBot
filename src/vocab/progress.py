"""Tổng hợp từ vựng cho trang Tiến bộ: số nhóm đã vững theo cấp, số thẻ theo hộp."""
import sqlite3

from src.vocab import cards
from src.vocab.groups import build_groups
from src.vocab.session import correct_words, get_group_mastery, group_status


def vocab_progress(con: sqlite3.Connection, user_id: str, settings: dict) -> dict:
    cfg = settings["vocab"]
    groups = build_groups(con, int(cfg["group_size"]), cfg["levels"])
    m, ok = get_group_mastery(con, user_id), correct_words(con, user_id)
    done = {g["id"] for g in groups if group_status(con, user_id, g, settings, m, ok)["mastered"]}
    levels = [{"level": lv, "groups": sum(1 for g in groups if g["level"] == lv),
               "mastered": sum(1 for g in groups if g["level"] == lv and g["id"] in done)} for lv in cfg["levels"]]
    boxes = {str(b): n for b, n in cards.box_counts(con, user_id).items()}
    return {"levels": levels, "boxes": boxes, "cards": sum(boxes.values())}
