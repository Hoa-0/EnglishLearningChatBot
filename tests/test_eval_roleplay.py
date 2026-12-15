"""Chấm tự động của scripts/eval_roleplay.py: khớp lỗi cài sẵn với lỗi phát hiện, tóm tắt, tổng hợp."""
import csv

from scripts import eval_roleplay as ev


def det(text, orig, kc, correction="x"):
    i = text.index(orig)
    return {"orig": orig, "correction": correction, "kc": kc, "char_start": i, "char_end": i + len(orig)}


def test_planted_span_whole_word_and_occurrence():
    assert ev.planted_span("I want a iced tea and a cake.", {"orig": "a", "occurrence": 2}) == (22, 23)


def test_match_requires_same_kc_and_overlap():
    text = "Hi, I want a iced coffee and two cake, please."
    planted = [{"orig": "a", "correction": "an", "kc": "K5", "occurrence": 1},
               {"orig": "cake", "correction": "cakes", "kc": "K13", "occurrence": 1}]
    found, missed, extra = ev.match_errors(text, planted, [det(text, " a ", "K5"), det(text, "cake", "K6"),
                                                           det(text, "please", "K2")])
    assert [e["kc"] for e in found] == ["K5"] and [e["kc"] for e in missed] == ["K13"]
    assert [d["kc"] for d in extra] == ["K6", "K2"]


def test_score_skips_side_question_and_checks_summary():
    sc = {"turns": [{"text": "Two cake.", "errors": [{"orig": "cake", "correction": "cakes", "kc": "K13",
                                                      "occurrence": 1}]},
                    {"text": "Từ 'đá' là gì?", "side_question": True, "errors": []}]}
    turns = [{"errors": [det("Two cake.", "cake", "K13")]}]
    r = ev.score(sc, turns, {"errors": [{"kc": "K13"}]}, True)
    assert (r["planted"], r["found"], r["extra_errors"], r["summary_kcs"], r["no_mastery"]) == (1, 1, 0, True, True)
    assert ev.score(sc, turns, {"errors": []}, False)["summary_kcs"] is False


def test_summarize_counts_manual_columns(tmp_path):
    p = tmp_path / "r.csv"
    with open(p, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, ev.FIELDS)
        w.writeheader()
        w.writerow({**{k: "" for k in ev.FIELDS}, "planted": 4, "found": 3, "extra_errors": 1, "summary_kcs": "True",
                    "no_mastery": "True", "in_role": "1", "level": "0", "no_inline_fix": "1"})
        w.writerow({**{k: "" for k in ev.FIELDS}, "planted": 3, "found": 3, "extra_errors": 0, "summary_kcs": "False",
                    "no_mastery": "True", "in_role": "1", "level": "1", "no_inline_fix": "1", "side_answer": "1"})
    r = ev.summarize(p)
    assert r["recall"] == 6 / 7 and r["summary_kcs_ok"] == 1 and r["in_role"] == {"graded": 2, "ok": 2}
    assert r["level"] == {"graded": 2, "ok": 1} and r["side_answer"] == {"graded": 1, "ok": 1}


def test_scenarios_load():
    assert len(ev.load_scenarios()) == 10
