"""Script đánh giá trợ lý: dựng đối tượng từ YAML, chạy kịch bản qua luồng thật, tự chấm phần tất định."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import eval_tutor  # noqa: E402
from src.chat.bot import ChatBot  # noqa: E402
from src.chat.intent import load_rules  # noqa: E402
from src.config import load_edges, load_kcs, load_settings  # noqa: E402
from src.db import connect, create_schema, load_graph  # noqa: E402
from src.kb.grammar import load_cards_from_config  # noqa: E402
from src.kb.search import build_index  # noqa: E402
from src.kb.store import write_kb  # noqa: E402

KCS = {k["code"]: k for k in load_kcs()}
DATA = {"essay": {"text": "She go to school and she like the weather. We eat rice.",
                  "edits": [{"orig": "go", "correction": "goes", "kc": "K4", "type": "R:VERB:SVA", "occurrence": 1},
                            {"orig": "like", "correction": "likes", "kc": "K4", "type": "R:VERB:SVA", "occurrence": 1},
                            {"orig": "eat", "correction": "ate", "kc": "K3", "type": "R:VERB:TENSE", "occurrence": 1}]}}


def test_essay_objects_from_yaml():
    objs = eval_tutor.essay_objects(DATA, KCS)
    assert [o.n for o in objs] == [1, 2, 3] and objs[2].ctx["orig"] == "eat"
    assert "We eat rice." in objs[2].ctx["sentence"]                     # không khớp "eat" trong "weather"


def test_score_ref_and_sources():
    sc = {"group": "error_ref", "expect_ref": 2, "expect_intent": "about_error"}
    assert eval_tutor.score(sc, {"ref": 2, "intent": "about_error", "out_of_range": False, "sources": []})["auto_ok"]
    assert not eval_tutor.score(sc, {"ref": 1, "intent": "about_error", "out_of_range": False, "sources": []})["auto_ok"]
    oor = {"group": "error_ref", "expect_ref": None, "expect_out_of_range": True}
    assert eval_tutor.score(oor, {"ref": None, "intent": "about_error", "out_of_range": True, "sources": []})["auto_ok"]
    kb = {"group": "knowledge", "expect_sources": ["K3", "vocab:borrow"]}
    assert eval_tutor.score(kb, {"ref": None, "intent": "knowledge", "out_of_range": False,
                                 "sources": [{"label": "x", "url": None, "word": "borrow"}]})["auto_ok"]
    assert not eval_tutor.score(kb, {"ref": None, "intent": "knowledge", "out_of_range": False,
                                     "sources": [{"label": "x", "url": None, "kc": "K5"}]})["auto_ok"]


def test_requires_confirmed():
    assert eval_tutor.main([]) == 2


def test_run_scenario_no_llm(tmp_path):
    con = connect(tmp_path / "e.db")
    create_schema(con)
    load_graph(con, load_kcs(), load_edges())
    write_kb(con, load_cards_from_config(), [], [], {})
    s = load_settings()
    sc = {"id": "t", "group": "error_ref", "turns": ["lỗi đầu tiên sai gì", "còn lỗi tiếp theo"], "focus_index": None}
    out = eval_tutor.run_scenario(sc, eval_tutor.essay_objects(DATA, KCS), con,
                                  build_index(con, s, include_unreviewed=True), ChatBot(llm=None, cfg=s["chat"]), s,
                                  load_rules())
    assert out["ref"] == 2 and out["source"] == "template" and out["text"]
