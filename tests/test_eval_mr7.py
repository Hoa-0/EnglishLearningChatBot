"""MR7: file bộ đánh giá chỉ chứa id/KC/dạng/mã băm (không câu chữ Cambridge), hai bộ không trùng."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SETS = ROOT / "data" / "curated" / "mr7_eval_sets.yaml"


def test_sets_hold_ids_only_and_do_not_overlap():
    data = yaml.safe_load(SETS.read_text(encoding="utf-8"))
    assert data["confirmed"] is True
    for part, keys in (("exercise", {"id", "kc", "type", "hash"}), ("essay", {"id", "kc", "hash"})):
        old, new = data[part]["old"], data[part]["new"]
        assert len(old) == len(new) == 40
        assert all(set(x) - {"flags"} == keys for x in old + new)
        assert all(set(x.get("flags", [])) <= set(data["flags"]) for x in old + new)
        assert not {x["id"] for x in old} & {x["id"] for x in new}
    essays = lambda items: {str(x["id"]).split("#")[0] for x in items}
    assert not essays(data["essay"]["old"]) & essays(data["essay"]["new"])


def test_anchor_rows_skip_rates_and_measure_agreement():
    import importlib.util
    spec = importlib.util.spec_from_file_location("eval_mr7", ROOT / "scripts" / "eval_mr7.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    key = {"G001": {"step": 0, "key": "exercise/old/1", "source": "llm"},
           "G002": {"step": 3, "key": "exercise/old/1", "source": "llm"},
           "G003": {"step": 0, "key": "exercise/old/1", "source": "llm", "anchor": True},
           "G004": {"step": 0, "key": "essay/new/W1", "source": "llm"},
           "G005": {"step": 0, "key": "essay/new/W1", "source": "llm", "anchor": True}}
    rows = [{"code": "G001", "kc": "K4", "correct": "1"}, {"code": "G002", "kc": "K4", "correct": "0"},
            {"code": "G003", "kc": "K4", "correct": "1"}, {"code": "G004", "kc": "K6", "correct": "0"},
            {"code": "G005", "kc": "K6", "correct": "1"}]
    res = m.summarize_grades(rows, key, {})
    assert res["step0/exercise/old"]["n"] == 1 and res["step3/exercise/old"]["correct"] == 0
    assert res["step0/essay/new"]["n"] == 1
    assert m.anchor_agreement(rows, key) == {"n": 2, "same": 1, "diff": ["G005"]}
