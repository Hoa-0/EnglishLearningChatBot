"""Nhóm từ theo cấp và thứ hạng NGSL; cấp mặc định của người học."""
from src.personal.profile import save_level
from src.vocab.groups import build_groups, default_level, get_group
from tests.vocab_helpers import make_vocab_db, word

LEVELS = ["A1", "A2", "B1", "B2"]
CFG = {"levels": LEVELS, "default_level": "A2"}


def test_groups_split_by_level_and_rank(tmp_path):
    words = [word(f"w{i:02d}", 100 - i, "A2") for i in range(45)]          # rank giảm dần theo i
    con = make_vocab_db(tmp_path, words, [])
    gs = [g for g in build_groups(con, 20, LEVELS) if g["level"] == "A2"]
    assert [len(g["words"]) for g in gs] == [20, 25]                         # 5 < 10 → gộp vào nhóm trước
    assert gs[0]["words"][0] == "w44" and gs[0]["words"][-1] == "w25"        # rank 56..75


def test_group_ids_and_labels(tmp_path):
    con = make_vocab_db(tmp_path)
    g = build_groups(con, 20, LEVELS)
    a2 = [x for x in g if x["level"] == "A2"]
    assert a2[0]["id"] == "A2-01" and a2[0]["label"] == "A2 · nhóm 1" and a2[0]["index"] == 1


def test_excludes_c1_and_null_level(tmp_path):
    con = make_vocab_db(tmp_path)
    allw = {w for g in build_groups(con, 20, LEVELS) for w in g["words"]}
    assert "paradigm" not in allw and "zzz" not in allw and "car" in allw


def test_small_level_single_group(tmp_path):
    con = make_vocab_db(tmp_path)
    a1 = [g for g in build_groups(con, 20, LEVELS) if g["level"] == "A1"]
    assert len(a1) == 1 and a1[0]["words"] == ["big", "cold", "hot", "small"]


def test_get_group_unknown_returns_none(tmp_path):
    con = make_vocab_db(tmp_path)
    assert get_group(con, "A2-99", 20, LEVELS) is None
    assert get_group(con, "C1-01", 20, LEVELS) is None
    assert get_group(con, "A1-01", 20, LEVELS)["words"][0] == "big"


def test_default_level(tmp_path):
    con = make_vocab_db(tmp_path)
    assert default_level(con, "u", CFG) == "A2"
    for low, want in [("B1", "B1"), ("C1", "B2"), ("A1", "A1"), ("C2", "B2")]:
        save_level(con, "u", "writing", low, low)
        assert default_level(con, "u", CFG) == want
