"""Đồng hồ dùng chung: test và scripts/seed_demo.py đặt được giờ giả (lịch ôn, dữ liệu nhiều ngày).

now() trả giờ UTC cùng dạng với datetime('now') của SQLite; today() là ngày lịch theo giờ máy (lịch ôn tính theo ngày).
"""
from contextlib import contextmanager
from datetime import date, datetime, timezone

_FAKE: datetime | None = None


def set_now(dt: datetime | None) -> None:
    """Đặt giờ giả (UTC, không múi giờ); None = đồng hồ thật."""
    global _FAKE
    _FAKE = dt


def _utc() -> datetime:
    return _FAKE if _FAKE is not None else datetime.now(timezone.utc).replace(tzinfo=None)


def now() -> str:
    return _utc().strftime("%Y-%m-%d %H:%M:%S")


def today() -> date:
    if _FAKE is not None:
        return _FAKE.date()
    return datetime.now().date()


@contextmanager
def frozen(dt: datetime):
    prev = _FAKE
    set_now(dt)
    try:
        yield
    finally:
        set_now(prev)
