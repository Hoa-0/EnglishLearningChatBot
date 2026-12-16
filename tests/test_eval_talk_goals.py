"""Script đánh giá chấm mục tiêu giao tiếp: bộ ca hợp lệ, tính khớp nhãn / chấm đạt sai, chạy với LLM giả."""
import json

from scripts import eval_talk_goals as ev
from src.chat import roleplay as rp
from src.chat import talk_goals as tg
from src.config import load_settings


import pytest


@pytest.mark.parametrize("name", ["v1", "v2"])
def test_cases_match_situation_goals(name):
    sits = rp.load_situations(load_settings())
    cases = ev.load_cases(ev.SETS[name])
    assert len(cases) == 10 and len({c["situation"] for c in cases}) == 10
    for c in cases:
        assert set(c["gold"]) == {g["id"] for g in sits[c["situation"]]["goals"]}
        assert all(role in ("bot", "user") for role, _ in c["turns"])


def test_score_counts_false_pass_and_fail():
    rows = [{"gold": True, "pred": True}, {"gold": False, "pred": True}, {"gold": True, "pred": False},
            {"gold": False, "pred": False}]
    s = ev.score(rows, {"min_accuracy": 0.85, "max_false_pass": 1})
    assert (s["n"], s["agree"], s["false_pass"], s["false_fail"]) == (4, 2, 1, 1)
    assert s["accuracy"] == 0.5 and s["passed"] is False


def test_run_with_oracle_llm_is_perfect():
    settings = load_settings()
    sits = rp.load_situations(settings)
    cases = ev.load_cases()
    by_sit = {c["situation"]: c for c in cases}

    def oracle(messages, max_new_tokens=100):
        text = messages[-1]["content"]
        case = next(c for s, c in by_sit.items() if sits[s]["setting"] in text)
        lines = [t for r, t in case["turns"] if r == "user"]
        out = []
        for i, g in enumerate(sits[case["situation"]]["goals"], start=1):
            done = case["gold"][g["id"]]
            real = next(k for k, t in enumerate(lines, start=1) if not tg.is_bare_ack(t))   # tránh lời đáp suông
            out.append({"task": i, "done": done, "line": real if done else None})
        return json.dumps(out)

    rows, summary = ev.run(oracle, cases, sits, settings)
    assert summary["accuracy"] == 1.0 and summary["false_pass"] == 0 and summary["passed"] is True
    assert len(rows) == sum(len(c["gold"]) for c in cases)


def test_v2_is_new_material():
    old = {t for c in ev.load_cases(ev.SETS["v1"]) for r, t in c["turns"] if r == "user"}
    new = {t for c in ev.load_cases(ev.SETS["v2"]) for r, t in c["turns"] if r == "user"}
    assert not {t for t in old & new if len(t.split()) >= 3}       # câu ngắn kiểu "Yes." trùng thì được
