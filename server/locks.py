"""Khóa theo hồ sơ: các endpoint ghi (nộp bài, gợi ý, sang bài, mở chặng, nộp bài viết) của cùng một người chạy lần
lượt, để hai yêu cầu chồng nhau (hai tab, bấm lại khi đang chấm) không cùng qua bước kiểm tra trạng thái rồi cùng ghi.
Ứng dụng chạy một tiến trình (uvicorn) nên khóa trong bộ nhớ là đủ."""
import threading
from collections import defaultdict
from contextlib import contextmanager

_LOCKS: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)
_GUARD = threading.Lock()


@contextmanager
def user_lock(user: str):
    with _GUARD:
        lock = _LOCKS[user]
    with lock:
        yield
