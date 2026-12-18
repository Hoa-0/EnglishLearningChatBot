"""Nhật ký thời gian phản hồi: mỗi request /api ghi một dòng vào bảng api_timing của DB đang dùng (đường dẫn
mẫu của route, phương thức, mã trạng thái, mili giây). Không ghi được (DB chưa có bảng, đang khóa…) thì bỏ qua —
không bao giờ làm hỏng request. Tóm tắt: scripts/measure_tasks.py."""
import sqlite3
import time
from pathlib import Path

from src import clock


def install(app, db_file) -> None:
    """db_file(request) → đường dẫn DB (như server.deps.db_file)."""

    @app.middleware("http")
    async def log_timing(request, call_next):
        if not request.url.path.startswith("/api"):
            return await call_next(request)
        t0 = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            ms = (time.perf_counter() - t0) * 1000
            route = getattr(request.scope.get("route"), "path", None) or request.url.path
            try:
                path = db_file(request)
                if Path(path).exists():
                    with sqlite3.connect(path, timeout=1) as con:
                        con.execute("INSERT INTO api_timing(route, method, status, ms, created_at) VALUES (?,?,?,?,?)",
                                    (route, request.method, status, round(ms, 2), clock.now()))
            except sqlite3.Error:
                pass
