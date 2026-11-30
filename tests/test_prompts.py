import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.prompts import FALLBACK, load_prompts


def test_prompts_ranked_by_essay_count(tmp_path):
    csv = tmp_path / "e.csv"
    csv.write_text("prompt,x\nA,1\nB,1\nB,1\nC,1\nC,1\nC,1\n", encoding="utf-8")
    assert load_prompts(2, csv) == ["C", "B"]


def test_fallback_without_ellipse_file(tmp_path):
    assert load_prompts(3, tmp_path / "missing.csv") == FALLBACK[:3]
