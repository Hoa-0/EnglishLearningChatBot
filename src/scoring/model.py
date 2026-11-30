"""Chấm bài viết bằng DeBERTa: 6 điểm trên thang 1–5.

    from src.scoring.model import score
    score(text)  # {"cohesion": 3.1, "syntax": ..., ...}

Mô hình nạp một lần (lần gọi đầu) rồi giữ trong bộ nhớ; chỉ đọc file cục bộ, không cần mạng.
Thứ tự đầu ra lấy từ config.id2label, kiểm khớp với `criteria` trong kc.yaml.
"""
import json
from functools import lru_cache
from pathlib import Path

import torch

from src.config import ROOT, load_criteria, load_settings

SCORE_MIN, SCORE_MAX = 1.0, 5.0


class Scorer:
    def __init__(self, model, tokenizer, expected: list[str], max_length: int,
                 goal_thresholds: dict[str, float] | None = None):
        id2label = {int(i): lab for i, lab in model.config.id2label.items()}
        labels = [id2label[i] for i in range(len(id2label))]
        if sorted(labels) != sorted(expected):
            raise ValueError(f"Nhãn đầu ra của mô hình {labels} không khớp tiêu chí {expected}")
        self.model, self.tokenizer = model.eval(), tokenizer
        self.labels, self.expected = labels, list(expected)
        self.max_length = max_length
        self.goal_thresholds = goal_thresholds or {}

    @classmethod
    def load(cls, model_dir: Path, max_length: int) -> "Scorer":
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        tok = AutoTokenizer.from_pretrained(model_dir, local_files_only=True)
        model = AutoModelForSequenceClassification.from_pretrained(
            model_dir, dtype=torch.float32, local_files_only=True)
        thresholds = None
        info = Path(model_dir) / "run_info.json"
        if info.exists():
            thresholds = json.loads(info.read_text(encoding="utf-8")).get("goal_thresholds_pred")
        return cls(model, tok, load_criteria(), max_length, thresholds)

    def score_batch(self, texts: list[str], batch_size: int = 4,
                    max_length: int | None = None) -> list[dict[str, float]]:
        if any(not t or not t.strip() for t in texts):
            raise ValueError("Bài viết rỗng")
        out = []
        for i in range(0, len(texts), batch_size):
            enc = self.tokenizer(texts[i:i + batch_size], truncation=True,
                                 max_length=max_length or self.max_length,
                                 padding=True, return_tensors="pt")
            with torch.no_grad():
                logits = self.model(input_ids=enc["input_ids"], attention_mask=enc["attention_mask"]).logits
            for row in logits.float().tolist():
                raw = dict(zip(self.labels, row))
                out.append({c: min(SCORE_MAX, max(SCORE_MIN, raw[c])) for c in self.expected})
        return out

    def score(self, text: str) -> dict[str, float]:
        return self.score_batch([text])[0]


def weak_criteria(scores: dict[str, float], thresholds: dict[str, float]) -> list[str]:
    """Tiêu chí có điểm dưới ngưỡng, theo thứ tự trong `scores`."""
    return [c for c, s in scores.items() if s < thresholds[c]]


@lru_cache(maxsize=1)
def get_scorer() -> Scorer:
    cfg = load_settings()["scoring"]
    return Scorer.load(ROOT / cfg["model_dir"], cfg["max_length"])


def score(text: str) -> dict[str, float]:
    return get_scorer().score(text)
