import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.eval_essay_explain import select_edits, summarize


def _essays():
    big = [{"kc": "K7", "orig": f"a{i}", "correction": "b", "char_start": i, "char_end": i + 1} for i in range(20)]
    small = [{"kc": "K5", "orig": "x", "correction": "the x", "char_start": 0, "char_end": 1}]
    none = [{"kc": None, "orig": "y", "correction": "z", "char_start": 0, "char_end": 1}]
    return [{"id": "e1", "text": "t" * 40, "edits": big + none}, {"id": "e2", "text": "x y", "edits": small}]


def test_select_balances_kcs_and_fills_from_larger():
    out = select_edits(_essays(), 6, seed=0)
    kcs = [o["kc"] for o in out]
    assert len(out) == 6 and kcs.count("K5") == 1 and kcs.count("K7") == 5 and None not in kcs
    assert len({(o["essay_id"], o["index"]) for o in out}) == 6


def test_select_is_deterministic():
    assert select_edits(_essays(), 4, seed=3) == select_edits(_essays(), 4, seed=3)


def test_select_round_robin_when_enough():
    essays = [{"id": "e", "text": "x", "edits": [{"kc": k, "orig": "", "correction": "a", "char_start": 0,
                                                  "char_end": 0} for k in ("K1", "K2", "K3") for _ in range(5)]}]
    out = select_edits(essays, 6, seed=0)
    assert sorted(o["kc"] for o in out) == ["K1", "K1", "K2", "K2", "K3", "K3"]


def test_summarize_skips_ungraded_rows():
    rows = [{"kc": "K1", "correct": "1"}, {"kc": "K1", "correct": "0"}, {"kc": "K2", "correct": "1"},
            {"kc": "K2", "correct": ""}, {"kc": "K3", "correct": " "}]
    s = summarize(rows)
    assert s["n"] == 3 and s["correct"] == 2 and abs(s["rate"] - 2 / 3) < 1e-9
    assert s["by_kc"] == {"K1": {"n": 2, "correct": 1}, "K2": {"n": 1, "correct": 1}}
    assert s["ungraded"] == 2 and s["mr6_rate"] == 0.625


def test_summarize_empty():
    assert summarize([])["rate"] is None
