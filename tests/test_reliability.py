"""KC dùng được cho chẩn đoán: cận dưới Wilson 95% của precision phát hiện >= 0,5 và đủ số dự đoán; trừ KC loại tay."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.config import load_settings
from src.diagnosis.reliability import reliable_precision, wilson_lower
from src.diagnosis.service import kc_precision

CFG = load_settings()


def test_settings_use_wilson_lower_bound():
    d = CFG["diagnosis"]
    assert d["wilson_z"] == 1.96 and d["min_wilson_lower"] == 0.5 and d["min_support"] == 30
    assert d["exclude_kcs"] == ["K7", "K10"]                  # loại sau kiểm tay 50 + 50 chỉnh sửa


def test_wilson_lower_known_values():
    assert abs(wilson_lower(29, 57, 1.96) - 0.383) < 0.001     # K9 trên W&I dev: P 0,509 nhưng cận dưới 0,383
    assert abs(wilson_lower(281, 502, 1.96) - 0.516) < 0.001   # K7: vẫn trên 0,5
    assert wilson_lower(0, 10, 1.96) == 0.0
    assert wilson_lower(0, 0, 1.96) == 0.0


def test_reliable_precision_drops_wide_intervals_and_small_support():
    per_kc = {"K1": {"tp": 263, "fp": 24}, "K9": {"tp": 29, "fp": 28}, "K14": {"tp": 7, "fp": 3},
              "K7": {"tp": 281, "fp": 221}}
    out = reliable_precision(per_kc, CFG)
    assert set(out) == {"K1", "K7"}
    assert abs(out["K1"] - 263 / 287) < 1e-12                  # giá trị ghi ra vẫn là precision


def test_kc_precision_skips_excluded_kcs(tmp_path):
    f = tmp_path / "p.json"
    f.write_text(json.dumps({"K4": 0.78, "K7": 0.56}), encoding="utf-8")
    cfg = dict(CFG, diagnosis=dict(CFG["diagnosis"], precision_file=str(f), exclude_kcs=["K7"]))
    assert kc_precision(cfg) == {"K4": 0.78}
