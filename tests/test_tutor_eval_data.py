"""Bộ kịch bản đánh giá trợ lý (data/curated/tutor_eval_scenarios.yaml) hợp lệ."""
import re
from collections import Counter

import yaml

from src.config import ROOT, load_kcs

PATH = ROOT / "data" / "curated" / "tutor_eval_scenarios.yaml"


def _nth(text, s, k):
    """Vị trí lần xuất hiện thứ k của s theo NGUYÊN TỪ (không khớp "eat" trong "weather")."""
    left = r"(?<!\w)" if re.match(r"\w", s) else ""          # ranh giới từ chỉ ở đầu/cuối là chữ
    right = r"(?!\w)" if re.search(r"\w$", s) else ""
    ms = list(re.finditer(left + re.escape(s) + right, text))
    return ms[k - 1].start() if len(ms) >= k else -1


def test_scenarios_valid():
    data = yaml.safe_load(PATH.read_text(encoding="utf-8"))
    text, edits, sc = data["essay"]["text"], data["essay"]["edits"], data["scenarios"]
    codes = {k["code"] for k in load_kcs()}
    assert 150 <= len(text.split()) <= 200
    pos = [_nth(text, e["orig"], e["occurrence"]) for e in edits]
    assert all(p >= 0 for p in pos) and pos == sorted(pos) and len(set(pos)) == len(pos)
    assert len(edits) >= 8 and len({e["kc"] for e in edits}) >= 5 and {e["kc"] for e in edits} <= codes
    assert Counter(s["group"] for s in sc) == {"error_ref": 10, "knowledge": 10}
    assert len({s["id"] for s in sc}) == 20
    for s in sc:
        assert 1 <= len(s["turns"]) <= 3
        if s.get("focus_index") is not None:
            assert 1 <= s["focus_index"] <= len(edits)
        if s["group"] == "error_ref":
            if s.get("expect_out_of_range"):
                assert s["expect_ref"] is None
            else:
                assert 1 <= s["expect_ref"] <= len(edits)
        else:
            for src in s["expect_sources"]:
                assert src in codes or (src.startswith("vocab:") and len(src) > 6)
