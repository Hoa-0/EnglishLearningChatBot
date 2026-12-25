import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.eval_gec import OUT, precision_file, precision_to_write  # noqa: E402
from src.config import load_settings  # noqa: E402


def test_precision_file_used_by_app_is_written_only_for_the_real_model():
    assert precision_file(detection=False, reference_only=False) == OUT / "kc_precision.json"
    assert precision_file(detection=True, reference_only=False) == OUT / "kc_precision_detection.json"
    assert precision_file(detection=True, reference_only=True) is None
    assert precision_file(detection=False, reference_only=True) is None


def test_only_the_app_precision_file_uses_the_wilson_rule():
    per_kc = {"K1": {"tp": 263, "fp": 24, "precision": 263 / 287}, "K9": {"tp": 29, "fp": 28, "precision": 29 / 57},
              "K14": {"tp": 7, "fp": 3, "precision": 0.7}}
    cfg = load_settings()
    assert set(precision_to_write(per_kc, True, cfg)) == {"K1"}            # K9: cận dưới Wilson 0,383
    assert set(precision_to_write(per_kc, False, cfg)) == {"K1", "K9"}     # K14: < 30 dự đoán
