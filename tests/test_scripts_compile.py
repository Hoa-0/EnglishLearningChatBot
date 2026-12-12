"""Mọi script trong scripts/ phải biên dịch được (lỗi cú pháp không bị phát hiện vì script ít khi được chạy)."""
import py_compile
from pathlib import Path

import pytest

SCRIPTS = sorted((Path(__file__).resolve().parents[1] / "scripts").glob("*.py"))


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.name)
def test_all_scripts_compile(path):
    py_compile.compile(str(path), doraise=True)
