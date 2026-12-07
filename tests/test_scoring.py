import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.config import ROOT, load_criteria, load_settings
from src.scoring.model import Scorer, weak_criteria

CRITERIA = ["cohesion", "syntax", "vocabulary", "phraseology", "grammar", "conventions"]


# --- mô hình giả: không cần file mô hình ----------------------------------
class FakeTokenizer:
    def __init__(self):
        self.calls = []

    def __call__(self, texts, truncation, max_length, padding=False, return_tensors=None):
        self.calls.append({"n": len(texts), "max_length": max_length, "truncation": truncation})
        n = len(texts)
        return {"input_ids": torch.ones(n, 3, dtype=torch.long), "attention_mask": torch.ones(n, 3, dtype=torch.long)}


class FakeModel(torch.nn.Module):
    def __init__(self, logits, id2label):
        super().__init__()
        self.logits = torch.tensor(logits, dtype=torch.float32)
        self.config = SimpleNamespace(id2label=id2label, num_labels=len(id2label))

    def forward(self, input_ids, attention_mask):
        return SimpleNamespace(logits=self.logits.repeat(input_ids.shape[0], 1))


def _scorer(logits, id2label=None, max_length=512):
    id2label = id2label or dict(enumerate(CRITERIA))
    return Scorer(FakeModel(logits, id2label), FakeTokenizer(), expected=CRITERIA, max_length=max_length)


def test_score_returns_six_criteria_clamped_to_1_5():
    s = _scorer([0.2, 6.3, 3.0, 2.5, 4.99, 1.0])
    out = s.score("Some essay text.")
    assert list(out) == CRITERIA
    assert out == pytest.approx({"cohesion": 1.0, "syntax": 5.0, "vocabulary": 3.0,
                                 "phraseology": 2.5, "grammar": 4.99, "conventions": 1.0})


def test_output_order_follows_config_id2label():
    # đầu ra số 0 là grammar trong config -> phải gán vào grammar, không theo vị trí
    id2label = {0: "grammar", 1: "cohesion", 2: "syntax", 3: "vocabulary", 4: "phraseology", 5: "conventions"}
    out = _scorer([4.0, 2.0, 2.1, 2.2, 2.3, 2.4], id2label).score("text")
    assert out["grammar"] == pytest.approx(4.0) and out["cohesion"] == pytest.approx(2.0)
    assert list(out) == CRITERIA                    # dict luôn theo thứ tự tiêu chí chuẩn


def test_labels_not_matching_criteria_raise():
    bad = {i: f"LABEL_{i}" for i in range(6)}
    with pytest.raises(ValueError, match="LABEL_0"):
        _scorer([3.0] * 6, bad)


def test_empty_text_raises():
    with pytest.raises(ValueError):
        _scorer([3.0] * 6).score("   ")


def test_truncates_at_configured_max_length():
    s = _scorer([3.0] * 6, max_length=512)
    s.score("text")
    s.score_batch(["a", "b", "c"], max_length=1024)
    assert s.tokenizer.calls[0] == {"n": 1, "max_length": 512, "truncation": True}
    assert s.tokenizer.calls[1]["max_length"] == 1024


def test_score_batch_splits_into_batches():
    s = _scorer([3.0] * 6)
    out = s.score_batch(["a"] * 5, batch_size=2)
    assert len(out) == 5 and [c["n"] for c in s.tokenizer.calls] == [2, 2, 1]


def test_weak_criteria_below_threshold():
    scores = dict(zip(CRITERIA, [2.9, 3.0, 3.5, 1.2, 4.0, 2.99]))
    assert weak_criteria(scores, {c: 3.0 for c in CRITERIA}) == ["cohesion", "phraseology", "conventions"]


# --- mô hình thật: bỏ qua nếu chưa chép models/ ------------------------------
MODEL_DIR = ROOT / load_settings()["scoring"]["model_dir"]
needs_model = pytest.mark.skipif(not (MODEL_DIR / "model.safetensors").exists(),
                                 reason=f"chưa có mô hình ở {MODEL_DIR}")

# Bài mẫu và điểm in ra ở mục 8 của notebooks/model_deberta_final.ipynb (Colab, max_length 512, làm tròn 2 chữ số)
SAMPLE_ESSAY = """
I think that students should be required to wear uniforms in school.
First of all, uniforms make everyone equal. Students don't have to worry about what to wear every morning, and they won't be bullied for not having expensive clothes.
Secondly, uniforms help students focus more on their studies rather than fashion.
However, some people argue that uniforms limit personal expression. While this is true, the benefits of wearing uniforms outweigh the disadvantages.
Therefore, schools should make uniforms mandatory to create a better learning environment.
"""
COLAB_SAMPLE = {"cohesion": 3.88, "syntax": 3.92, "vocabulary": 3.95,
                "phraseology": 3.91, "grammar": 4.18, "conventions": 4.10}


@needs_model
def test_real_model_matches_colab_on_notebook_sample():
    from src.scoring.model import score
    out = score(SAMPLE_ESSAY)
    assert list(out) == load_criteria()
    for c, v in COLAB_SAMPLE.items():
        assert abs(out[c] - v) <= 0.01, (c, out[c], v)


@needs_model
def test_settings_eval_errors_match_run_info():
    import json
    run = json.loads((MODEL_DIR / "run_info.json").read_text(encoding="utf-8"))["eval"]
    ev = load_settings()["scoring"]["eval"]
    for c in CRITERIA:
        assert ev["rmse_full"][c] == pytest.approx(run[f"rmse_{c}"], abs=1e-4)
        assert ev["rmse_200w"][c] == pytest.approx(run[f"short_rmse_{c}"], abs=1e-4)
        assert ev["len_drop_200w"][c] == pytest.approx(run[f"len_drop_{c}"], abs=1e-3)
    assert ev["mcrmse_full"] == pytest.approx(run["mcrmse"], abs=1e-4)
    assert ev["mcrmse_200w"] == pytest.approx(run["mcrmse_short"], abs=1e-4)


@needs_model
def test_real_model_thresholds_from_run_info():
    from src.scoring.model import get_scorer
    assert get_scorer().goal_thresholds == {c: 3.0 for c in CRITERIA}
