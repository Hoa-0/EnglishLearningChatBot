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


_FROM_ENV_FILE: dict[str, str] = {}       # biến do load_env đặt (để cập nhật/gỡ khi .env đổi)


def _parse_env(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.removeprefix("export ").split("=", 1)
        key, val = key.strip(), val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        elif " #" in val:                                 # chú thích cuối dòng khi không có dấu nháy
            val = val.split(" #", 1)[0].rstrip()
        if key:
            out[key] = val
    return out


def load_env(path: Path | None = None) -> dict[str, str]:
    """Nạp file .env (mặc định ROOT/.env) vào os.environ. Gọi lại mỗi lần cần (ứng dụng gọi mỗi lượt chạy) để
    nhận thay đổi của file: biến lấy từ .env được cập nhật, hoặc gỡ khi bị xóa khỏi file. Biến đặt sẵn trong shell
    trước đó luôn được ưu tiên, .env không ghi đè. Không có file thì không làm gì. Trả về các biến đọc được."""
    path = path or ROOT / ".env"
    try:
        new = _parse_env(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        new = {}
    for key, old in list(_FROM_ENV_FILE.items()):
        if key not in new:
            if os.environ.get(key) == old:
                os.environ.pop(key)
            del _FROM_ENV_FILE[key]
    for key, val in new.items():
        if key in os.environ and key not in _FROM_ENV_FILE:
            continue                                      # biến của shell
        os.environ[key] = val
        _FROM_ENV_FILE[key] = val
    return new


def db_path() -> Path:
    """DB của ứng dụng; biến môi trường TLCN_DB thay thế (bản sao để chạy thử, DB tạm trong test).
    Đường dẫn tương đối tính từ thư mục project, không phụ thuộc thư mục đang đứng khi chạy lệnh."""
    override = os.environ.get("TLCN_DB")
    if not override:
        return ROOT / load_settings()["db_path"]
    p = Path(override)
    return p if p.is_absolute() else ROOT / p


def load_analysis() -> dict:
    """Câu chữ trang phân tích: mô tả nấc điểm từng tiêu chí, chú giải số thống kê."""
    return _load("analysis.yaml")
