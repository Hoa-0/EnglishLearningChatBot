"""Ước lượng trình độ viết theo CEFR từ 6 điểm DeBERTa + 2 số thống kê, bằng hồi quy thứ bậc (cumulative logit,
tự viết bằng numpy/scipy). Huấn luyện trên nhãn người chấm của W&I 2024 (scripts/train_cefr.py).

P(y <= k) = sigmoid(cut_k - x·w), x đã chuẩn hóa. Ngưỡng tham số hóa cut_0 + tổng exp(delta) để luôn tăng dần.
Kết quả hiển thị là một khoảng nấc liên tục (không phải một nấc), vì sai số DeBERTa và nhãn CEFR đều có nhiễu.
"""
import json
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit

from src.analysis.report import essay_stats
from src.config import ROOT, load_criteria

LEVELS = ["A2", "A2+", "B1", "B1+", "B2", "B2+", "C1", "C1+", "C2"]
MODEL_PATH = ROOT / "models" / "cefr" / "cefr_v1.json"
CLIP_Z = 4.0                                  # đặc trưng ngoài vùng huấn luyện bị kẹp ±4 độ lệch chuẩn


def map_label(label: str) -> str:
    """A1, A1+ rất ít bài (12/5.050) nên gộp vào A2."""
    return "A2" if label in ("A1", "A1+") else label


def features(scores: dict, stats: dict) -> list[float]:
    return [float(scores[c]) for c in load_criteria()] + [float(stats["avg_sentence_len"]),
                                                          float(stats["mattr"] or 0.0)]


def _cuts(theta: np.ndarray, k: int) -> np.ndarray:
    return theta[0] + np.concatenate([[0.0], np.cumsum(np.exp(theta[1:k - 1]))])


def _cum(X: np.ndarray, w: np.ndarray, cuts: np.ndarray) -> np.ndarray:
    """Xác suất tích lũy, thêm cột 0 và 1 ở hai đầu: shape (n, K + 1)."""
    eta = X @ w
    c = expit(cuts[None, :] - eta[:, None])
    n = len(X)
    return np.hstack([np.zeros((n, 1)), c, np.ones((n, 1))])


def fit_ordinal(X, y, l2: float, n_levels: int = len(LEVELS)) -> dict:
    X, y = np.asarray(X, float), np.asarray(y, int)
    n, d = X.shape
    k = n_levels

    def nll(params):
        w, theta = params[:d], params[d:]
        cuts = _cuts(theta, k)
        cum = _cum(X, w, cuts)
        p = cum[np.arange(n), y + 1] - cum[np.arange(n), y]
        return -np.log(np.clip(p, 1e-12, None)).sum() / n + l2 * (w @ w)

    prior = np.bincount(y, minlength=k) + 0.5
    cum_prior = np.cumsum(prior)[:-1] / prior.sum()
    c0 = np.log(cum_prior / (1 - cum_prior))
    theta0 = np.concatenate([[c0[0]], np.log(np.maximum(np.diff(c0), 1e-3))])
    res = minimize(nll, np.concatenate([np.zeros(d), theta0]), method="L-BFGS-B")
    w, theta = res.x[:d], res.x[d:]
    return {"w": w.tolist(), "cuts": _cuts(theta, k).tolist()}


def predict_proba(model: dict, X) -> np.ndarray:
    X = np.atleast_2d(np.asarray(X, float))
    cum = _cum(X, np.asarray(model["w"]), np.asarray(model["cuts"]))
    p = np.clip(np.diff(cum, axis=1), 0.0, None)
    return p / p.sum(axis=1, keepdims=True)


def interval(probs, mass: float) -> tuple[int, int, int]:
    """Đoạn nấc liên tục ngắn nhất chứa nấc có xác suất cao nhất và có tổng >= mass (hòa: tổng lớn hơn)."""
    p = np.asarray(probs, float)
    mode = int(p.argmax())
    best = None
    for lo in range(mode + 1):
        for hi in range(mode, len(p)):
            s = p[lo:hi + 1].sum()
            if s >= mass - 1e-12:
                key = (hi - lo, -s)
                if best is None or key < best[0]:
                    best = (key, lo, hi)
                break
    if best is None:
        return 0, len(p) - 1, mode
    return best[1], best[2], mode


class CefrModel:
    def __init__(self, data: dict):
        self.data = data
        self.mean = np.asarray(data["mean"], float)
        std = np.asarray(data["std"], float)
        self.std = np.where(std > 1e-9, std, 1.0)
        self.levels = data.get("levels", LEVELS)
        self.window = int(data.get("mattr_window", 50))

    @classmethod
    def load(cls, path: Path = MODEL_PATH) -> "CefrModel | None":
        try:
            return cls(json.loads(Path(path).read_text(encoding="utf-8")))
        except (FileNotFoundError, json.JSONDecodeError, KeyError):
            return None

    @property
    def version(self) -> str:
        return self.data.get("version", "cefr_v1")

    @property
    def test(self) -> dict | None:
        return self.data.get("test")

    def standardise(self, raw: list[float]) -> np.ndarray:
        return np.clip((np.asarray(raw, float) - self.mean) / self.std, -CLIP_Z, CLIP_Z)

    def estimate(self, scores: dict, text: str, mass: float = 0.8) -> dict:
        x = self.standardise(features(scores, essay_stats(text, self.window)))
        p = predict_proba(self.data, x[None, :])[0]
        lo, hi, mode = interval(p, mass)
        return {"label": self.levels[mode], "low": self.levels[lo], "high": self.levels[hi],
                "probs": {lvl: float(v) for lvl, v in zip(self.levels, p)}}
