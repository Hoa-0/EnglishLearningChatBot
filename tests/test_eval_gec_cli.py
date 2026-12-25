import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.eval_gec import OUT, precision_file  # noqa: E402


def test_precision_file_used_by_app_is_written_only_for_the_real_model():
    assert precision_file(detection=False, reference_only=False) == OUT / "kc_precision.json"
    assert precision_file(detection=True, reference_only=False) == OUT / "kc_precision_detection.json"
    assert precision_file(detection=True, reference_only=True) is None
    assert precision_file(detection=False, reference_only=True) is None
