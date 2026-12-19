"""Căn cứ từ kho tri thức cho trợ lý: thẻ chưa kiểm chỉ dùng phần kc.yaml, nghĩa máy dịch chưa kiểm không dùng."""
import pytest

from src.chat.grounding import ground_kc, ground_question, ground_word, sources_line, template_answer
from src.config import load_edges, load_kcs, load_settings
from src.db import connect, create_schema, load_graph
from src.kb.grammar import load_cards_from_config
from src.kb.search import build_index
from src.kb.store import write_kb

KCS = {k["code"]: k for k in load_kcs()}


def _word(word, meaning=None, reviewed=False):
    return {"word": word, "rank": 1500, "pos": ["verb"], "cefr": "A2", "cefr_by_pos": [("verb", "A2")],
            "definition_en": f"definition of {word}", "example_en": None, "forms": [word]}


@pytest.fixture
def con(tmp_path):
    c = connect(tmp_path / "g.db")
    create_schema(c)
    load_graph(c, load_kcs(), load_edges())
    cards = load_cards_from_config()
    for card in cards:
        card["reviewed"] = card["kc"] == "K3"          # chỉ K3 đã kiểm
    write_kb(c, cards, [_word("avoid"), _word("borrow")], [],
             {"avoid": {"meaning_vi": "tránh né", "source": "qwen", "reviewed": False},
              "borrow": {"meaning_vi": "mượn", "source": "qwen", "reviewed": True}})
    return c


def test_unreviewed_card_uses_kc_yaml_only(con):
    g = ground_kc(con, "K5")
    card = next(c for c in load_cards_from_config() if c["kc"] == "K5")
    assert KCS["K5"]["rule"] in g.context and KCS["K5"]["cause_vi"] in g.context
    assert KCS["K5"]["example_wrong"] in g.context
    assert not any(p in g.context for p in card["points"])
    assert g.sources == [{"label": f"Kỹ năng: {KCS['K5']['label_vi']}", "url": None, "kc": "K5"}] and g.kcs == ["K5"]


def test_reviewed_card_adds_points_and_link(con):
    g = ground_kc(con, "K3")
    card = next(c for c in load_cards_from_config() if c["kc"] == "K3")
    assert card["points"][0] in g.context
    assert g.sources == [{"label": f"Thẻ ngữ pháp: {KCS['K3']['label_vi']}", "url": "/grammar/K3", "kc": "K3"}]


def test_word_hides_unreviewed_meaning(con):
    g = ground_word(con, "avoid")
    assert "definition of avoid" in g.context and "tránh né" not in g.context
    assert g.sources == [{"label": "Từ vựng: avoid", "url": "/vocab/avoid", "word": "avoid"}] and g.words == ["avoid"]
    assert "mượn" in ground_word(con, "borrow").context


def test_question_finds_kc_and_word(con):
    idx = build_index(con, load_settings(), include_unreviewed=True)
    g = ground_question(con, idx, "Khi nào dùng mạo từ a an the?", load_settings())
    assert "K5" in g.kcs and g.context
    g = ground_question(con, idx, "borrow nghĩa là gì", load_settings())
    assert "borrow" in g.words


def test_question_threshold(con):
    idx = build_index(con, load_settings(), include_unreviewed=True)
    g = ground_question(con, idx, "zzqx wwpt", load_settings())
    assert g.context == "" and g.sources == []


def test_kc_hint_first(con):
    idx = build_index(con, load_settings(), include_unreviewed=True)
    g = ground_question(con, idx, "borrow nghĩa là gì", load_settings(), kc_hint="K4")
    assert g.kcs[0] == "K4" and g.sources[0]["label"].startswith("Kỹ năng")


def test_vocab_terms_skip_common_words(con):
    from src.chat.grounding import vocab_terms
    write_kb(con, [], [_word("borrow"), {**_word("the"), "rank": 1}], [], {})
    assert vocab_terms(con, "the borrow nghĩa là gì", 300) == ["borrow"]


def test_template_answer_and_sources_line(con):
    g = ground_kc(con, "K5")
    assert KCS["K5"]["rule"] in template_answer(g)
    assert sources_line(g) == f"Nguồn: Kỹ năng: {KCS['K5']['label_vi']}"
    w = ground_word(con, "avoid")
    assert "definition of avoid" in template_answer(w) and "tránh né" not in template_answer(w)
