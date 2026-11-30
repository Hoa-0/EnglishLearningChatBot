"""Đọc các file cấu hình trong config/."""
import copy
import os
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = ROOT / "config"

CEFR_ORDER = ["A1", "A2", "B1", "B2", "C1", "C2"]


@lru_cache(maxsize=16)
def _parse(name: str, mtime_ns: int):
    with open(CONFIG_DIR / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _load(name: str) -> dict:
    """Đọc YAML có cache theo (tên file, thời điểm sửa): đọc lại khi file đổi. Trả về bản sao để nơi gọi sửa
    thoải mái mà không ảnh hưởng lần gọi sau (bộ mô phỏng gọi hàng chục nghìn lần, parse YAML mỗi lần rất chậm)."""
    return copy.deepcopy(_parse(name, (CONFIG_DIR / name).stat().st_mtime_ns))


def load_kcs() -> list[dict]:
    return _load("kc.yaml")["kcs"]


def load_criteria() -> list[str]:
    return _load("kc.yaml")["criteria"]


def load_edges() -> dict:
    return _load("edges.yaml")


def load_settings() -> dict:
    return _load("settings.yaml")


def db_path() -> Path:
    """DB của ứng dụng; biến môi trường TLCN_DB thay thế (bản sao để chạy thử, DB tạm trong test).
    Đường dẫn tương đối tính từ thư mục project, không phụ thuộc thư mục đang đứng khi chạy lệnh."""
    override = os.environ.get("TLCN_DB")
    if not override:
        return ROOT / load_settings()["db_path"]
    p = Path(override)
    return p if p.is_absolute() else ROOT / p
