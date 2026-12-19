"""Phụ thuộc dùng chung cho các endpoint: kết nối DB theo request, người dùng hiện tại, cấu hình, máy phục vụ,
trợ lý, kho bài, bộ chấm. Test thay bằng `app.dependency_overrides` hoặc monkeypatch."""
import sqlite3
import threading
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote

from fastapi import Depends, Header, HTTPException, Request

from src import config
from src.chat.bot import ChatBot
from src.config import load_kcs, load_settings
from src.db import connect, create_schema
from src.diagnosis.service import serve_from_config
from src.kb.search import Index, build_index
from src.kb.store import kb_version
from src.planner.path import ExerciseBank
from src.prompts import load_prompts
from src.scoring import model as scoring

_BANKS: dict[str, ExerciseBank] = {}
_KB_INDEX: dict[tuple[str, bool], tuple[str | None, Index]] = {}   # (DB, có thẻ chưa kiểm) → (phiên bản, chỉ mục)
_KB_LOCK = threading.Lock()       # request đến cùng lúc khi chỉ mục chưa có: chỉ dựng một lần
_READY: set[str] = set()          # DB đã kiểm (lược đồ + KC + kho): không chạy lại DDL mỗi request (tránh tranh khóa ghi)


def db_file(request: Request) -> str:
    return request.app.state.db_path or str(config.db_path())


def get_con(request: Request):
    """Một kết nối SQLite mỗi request. DB phải tồn tại sẵn và đã nạp KC + kho bài: sqlite3 tự tạo file rỗng nếu
    đường dẫn sai, nên kiểm tra trước khi mở."""
    path = db_file(request)
    if not Path(path).exists():
        raise HTTPException(503, f"Không tìm thấy DB `{path}`. Kiểm tra biến môi trường TLCN_DB (đường dẫn tương "
                                 "đối tính từ thư mục project) hoặc tùy chọn --db; muốn chạy trên bản sao thì chép "
                                 "`data/app.db` sang đường dẫn đó trước.")
    con = connect(path, check_same_thread=False)
    try:
        if path in _READY:
            yield con
            return
        create_schema(con)
        n_kc = con.execute("SELECT COUNT(*) FROM kc").fetchone()[0]
        n_ex = con.execute("SELECT COUNT(*) FROM exercise").fetchone()[0]
        if n_kc < len(load_kcs()) or n_ex == 0:
            raise HTTPException(503, f"DB `{path}` chưa sẵn sàng: {n_kc}/{len(load_kcs())} kỹ năng, {n_ex} bài tập. "
                                     "Chạy `python scripts/init_db.py` rồi `python scripts/load_bank.py` (hoặc chép "
                                     "`data/app.db` đã nạp sẵn).")
        _READY.add(path)
        yield con
    finally:
        con.close()


def get_user(x_user: str | None = Header(None)) -> str:
    name = unquote(x_user or "").strip()
    if not name:
        raise HTTPException(401, "Chưa chọn hồ sơ: hãy chọn hoặc tạo hồ sơ ở trang đầu.")
    return name


def get_settings() -> dict:
    return load_settings()


def get_serve(settings: dict = Depends(get_settings)):
    """Máy phục vụ (Colab/Kaggle) theo .env/settings, đọc lại mỗi request (rẻ) để sửa .env không cần khởi động lại."""
    config.load_env()
    return serve_from_config(settings)


def get_bot(serve=Depends(get_serve), settings: dict = Depends(get_settings)) -> ChatBot:
    return ChatBot(serve.chat if serve else None, settings)


def get_bank(request: Request, con: sqlite3.Connection = Depends(get_con)) -> ExerciseBank:
    path = db_file(request)
    if path not in _BANKS:
        _BANKS[path] = ExerciseBank.from_db(con)
    return _BANKS[path]


def get_scorer():
    return scoring.get_scorer()


@lru_cache(maxsize=1)
def prompts() -> tuple[str, ...]:
    return tuple(load_prompts(29))


def _kb_index(request: Request, con: sqlite3.Connection, settings: dict, include_unreviewed: bool) -> Index:
    """Chỉ mục tìm kiếm của kho tri thức, dựng lại khi build_kb.py ghi phiên bản mới (không theo mtime DB: mỗi lần
    người học nộp bài DB đã đổi)."""
    key, version = (db_file(request), include_unreviewed), kb_version(con)
    cached = _KB_INDEX.get(key)
    if cached is None or cached[0] != version:
        with _KB_LOCK:
            cached = _KB_INDEX.get(key)
            if cached is None or cached[0] != version:
                cached = (version, build_index(con, settings, include_unreviewed=include_unreviewed))
                _KB_INDEX[key] = cached
    return cached[1]


def get_kb_index(request: Request, con: sqlite3.Connection = Depends(get_con),
                 settings: dict = Depends(get_settings)) -> Index:
    """Chỉ mục cho trang tra cứu: chỉ thẻ ngữ pháp đã kiểm."""
    return _kb_index(request, con, settings, False)


def get_kb_index_all(request: Request, con: sqlite3.Connection = Depends(get_con),
                     settings: dict = Depends(get_settings)) -> Index:
    """Chỉ mục cho trợ lý: có cả thẻ chưa kiểm để tìm ra KC; nội dung đưa vào câu trả lời vẫn theo src.chat.grounding
    (thẻ chưa kiểm chỉ dùng phần kc.yaml)."""
    return _kb_index(request, con, settings, True)
