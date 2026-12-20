"""Thẻ ngữ pháp: ghép kc.yaml + data/curated/grammar_cards.yaml."""
import pytest
import yaml

from src.config import load_kcs
from src.kb.grammar import CARDS_PATH, card_search_text, load_cards, load_cards_from_config, render_preview


def test_cards_cover_all_kcs():
    cards = load_cards_from_config()
    assert [c["kc"] for c in cards] == [k["code"] for k in load_kcs()]
    assert len(cards) == 14 and cards[0]["id"] == "grammar:K1"


def test_card_merges_kc_yaml():
    k5 = next(k for k in load_kcs() if k["code"] == "K5")
    card = next(c for c in load_cards_from_config() if c["kc"] == "K5")
    assert card["rule"] == k5["rule"] and card["cause_vi"] == k5["cause_vi"] and card["title"] == k5["label_vi"]
    assert 3 <= len(card["pairs"]) <= 4 and 3 <= len(card["points"]) <= 5 and len(card["keywords_vi"]) >= 6
    assert card["pairs"][0] == {"wrong": k5["example_wrong"], "right": k5["example_right"], "explanation": None}
    assert card["pairs"][1]["explanation"] == k5["explain_example"]["explanation"]
    for c in load_cards_from_config():
        assert 3 <= len(c["pairs"]) <= 4 and 3 <= len(c["points"]) <= 5 and len(c["keywords_vi"]) >= 6, c["kc"]
        assert c["sources"] and c["reviewed"] in (True, False)


def _min_cards(kcs, **extra):
    base = {"points": ["a", "b", "c"], "pairs": [], "keywords_vi": [], "keywords_en": [], "see_also": [],
            "sources": ["x"], "reviewed": False}
    return {k["code"]: dict(base) for k in kcs} | extra


def test_see_also_includes_similar_edges():
    kcs = load_kcs()
    cards = {c["kc"]: c for c in load_cards(kcs, _min_cards(kcs), [("K4", "K13")])}
    assert "K13" in cards["K4"]["see_also"] and "K4" in cards["K13"]["see_also"]


def test_unknown_kc_in_cards_yaml_raises():
    kcs = load_kcs()
    with pytest.raises(ValueError):
        load_cards(kcs, _min_cards(kcs, K99=_min_cards(kcs)["K1"]), [])


def test_missing_kc_in_cards_yaml_raises():
    kcs = load_kcs()
    cards = _min_cards(kcs)
    del cards["K3"]
    with pytest.raises(ValueError):
        load_cards(kcs, cards, [])


def test_preview_marks_unreviewed():
    cards = load_cards_from_config()                     # không phụ thuộc thẻ thật đã kiểm hay chưa
    cards = [{**c, "reviewed": i != 0} for i, c in enumerate(cards)]
    text = render_preview(cards)
    assert text.count("chưa kiểm (đang ẩn)") == 1 and text.count("**Trạng thái:** đã kiểm") == 13
    assert text.count("## ") == 14


def test_search_text_has_title_and_body():
    card = next(c for c in load_cards_from_config() if c["kc"] == "K5")
    st = card_search_text(card)
    assert "mạo từ" in st["title"].lower() and "article" in st["title"]
    assert card["rule"] in st["body"] and card["cause_vi"] in st["body"]


def test_cards_yaml_is_valid_yaml():
    assert set(yaml.safe_load(CARDS_PATH.read_text(encoding="utf-8"))) == {k["code"] for k in load_kcs()}
