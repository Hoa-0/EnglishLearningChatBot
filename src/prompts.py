"""Đề viết cho giao diện (ngày 8).

ELLIPSE chỉ lưu TÊN đề (cột `prompt`), không có nội dung đề gốc. Giao diện dùng N đề có nhiều bài nhất
kèm câu hướng dẫn chung do dự án viết (INSTRUCTION) — không phải đề gốc của ELLIPSE.
"""
from pathlib import Path

import pandas as pd

from src.config import ROOT

ELLIPSE = ROOT / "data" / "raw" / "ellipse" / "ELLIPSE_Final_github_train.csv"
INSTRUCTION = ("Write one paragraph of 150–250 words giving your opinion on this topic. "
               "Explain your reasons and give examples.")
FALLBACK = ["Distance learning", "Career commitment", "Success and failure", "Being busy", "Positive attitudes"]


def load_prompts(n: int = 29, path: Path = ELLIPSE) -> list[str]:
    """Tên n đề có nhiều bài nhất trong ELLIPSE; nếu không có file thì dùng danh sách dự phòng."""
    if not Path(path).exists():
        return FALLBACK[:n]
    counts = pd.read_csv(path, usecols=["prompt"])["prompt"].value_counts()
    return counts.index[:n].tolist()
