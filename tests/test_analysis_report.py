import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.analysis.report import error_summary, essay_stats, strengths_weaknesses

UI = {"score_bands": [3.0, 3.75], "score_labels": ["Cần luyện", "Khá", "Tốt"]}


# --- essay_stats -------------------------------------------------------------------------
def test_stats_counts_words_and_sentences():
    s = essay_stats("I like cats. They are cute! Do you agree?", window=50)
    assert s["words"] == 9 and s["sentences"] == 3
    assert s["avg_sentence_len"] == pytest.approx(3.0)


def test_mattr_repeated_text_is_low_and_varied_text_is_one():
    rep = " ".join(["the cat"] * 60) + "."
    uniq = " ".join(f"w{i}" for i in range(120)) + "."
    assert essay_stats(rep, window=50)["mattr"] == pytest.approx(2 / 50)
    assert essay_stats(uniq, window=50)["mattr"] == pytest.approx(1.0)


def test_mattr_is_case_and_punctuation_insensitive():
    a = essay_stats("The cat, the CAT; the cat.", window=3)["mattr"]
    assert a == pytest.approx(2 / 3)


def test_text_shorter_than_window_uses_plain_ttr():
    assert essay_stats("a b a b c.", window=50)["mattr"] == pytest.approx(3 / 5)


@pytest.mark.parametrize("text", ["", "   \n\n  ", "... !!! ?? -- ,,", "\n\n.\n\n"])
def test_empty_or_punctuation_only_does_not_divide_by_zero(text):
    s = essay_stats(text, window=50)
    assert s["words"] == 0 and s["mattr"] is None and s["avg_sentence_len"] == 0.0


def test_newlines_do_not_create_empty_sentences():
    s = essay_stats("First line here.\n\n\nSecond line here.\n", window=50)
    assert s["sentences"] == 2 and s["avg_sentence_len"] == pytest.approx(3.0)


# --- strengths_weaknesses ----------------------------------------------------------------
def test_strengths_are_good_band_and_never_weaknesses():
    scores = {"cohesion": 4.0, "syntax": 3.9, "grammar": 2.5, "vocabulary": 3.2}
    out = strengths_weaknesses(scores, UI, 3.0, ["grammar"])
    assert out == {"strengths": ["cohesion", "syntax"], "weaknesses": ["grammar"]}


def test_no_good_band_falls_back_to_highest_above_threshold():
    scores = {"cohesion": 3.4, "syntax": 3.1, "grammar": 2.5}
    assert strengths_weaknesses(scores, UI, 3.0, ["grammar"])["strengths"] == ["cohesion"]


def test_no_strength_when_everything_below_threshold():
    scores = {"cohesion": 2.9, "grammar": 2.5}
    assert strengths_weaknesses(scores, UI, 3.0, ["grammar", "cohesion"])["strengths"] == []


def test_fallback_strength_excludes_goal_criteria():
    scores = {"cohesion": 3.4, "grammar": 3.2}                 # cohesion là mục tiêu (2 tiêu chí thấp nhất)
    out = strengths_weaknesses(scores, UI, 3.0, ["cohesion"])
    assert out["strengths"] == ["grammar"] and not set(out["strengths"]) & set(out["weaknesses"])


# --- error_summary -----------------------------------------------------------------------
def _e(kc, sev="error", group="grammar"):
    return {"kc": kc, "severity": sev, "group": group}


def test_error_summary_counts_errors_only():
    edits = [_e("K3"), _e("K3"), _e("K5"), _e("K1", group="conventions"), _e("K7", "suggestion", "vocabulary"),
             _e("K4"), _e("K4"), _e("K4")]
    out = error_summary(edits, 200)
    assert out["per_100_words"] == pytest.approx(3.5)
    assert out["top_kcs"] == [{"kc": "K4", "n": 3}, {"kc": "K3", "n": 2}, {"kc": "K1", "n": 1}]   # K1 trước K5
    assert {"key": "grammar", "n": 6} in out["by_group"] and {"key": "conventions", "n": 1} in out["by_group"]
    assert all(g["key"] != "vocabulary" for g in out["by_group"])


def test_error_summary_ties_broken_by_kc_order_and_skips_unknown_kc():
    out = error_summary([_e("K10"), _e("K2"), _e(None, group="other")], 100)
    assert [t["kc"] for t in out["top_kcs"]] == ["K2", "K10"]
    assert out["per_100_words"] == pytest.approx(3.0)


def test_error_summary_zero_words():
    assert error_summary([], 0)["per_100_words"] == 0.0
