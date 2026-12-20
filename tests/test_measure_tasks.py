"""Đo tự động: tóm tắt thời gian theo route (trung vị, p95), tổng hợp kết quả 5 nhiệm vụ mẫu."""
import pytest

from scripts import measure_tasks as pm


def test_percentile_nearest_rank():
    xs = list(range(1, 101))
    assert pm.percentile(xs, 50) == 50 and pm.percentile(xs, 95) == 95 and pm.percentile([7], 95) == 7


def test_timing_summary_groups_by_route_and_method():
    rows = [("/api/essays", "POST", 201, ms) for ms in (1000, 2000, 3000)] + [("/api/essays", "GET", 200, 5.0)]
    s = pm.timing_summary(rows)
    post = next(r for r in s if r["route"] == "/api/essays" and r["method"] == "POST")
    assert post == {"route": "/api/essays", "method": "POST", "n": 3, "errors": 0, "p50_s": 2.0, "p95_s": 3.0,
                    "max_s": 3.0}


def test_task_summary_rates_and_steps():
    runs = [{"task": "essay", "ok": True, "requests": 2, "seconds": 10.0},
            {"task": "essay", "ok": False, "requests": 1, "seconds": 5.0, "error": "x"},
            {"task": "reading", "ok": True, "requests": 3, "seconds": 1.0}]
    s = {r["task"]: r for r in pm.task_summary(runs)}
    assert s["essay"]["completion"] == pytest.approx(0.5) and s["essay"]["requests_mean"] == 1.5
    assert s["reading"]["completion"] == 1.0 and s["essay"]["errors"] == ["x"]


def test_markdown_records_server_hardware():
    md = pm.render_md([], [], {"gpus": 1, "qwen_replicas": None, "qwen_4bit": False, "qwen_model": "Q"})
    assert "1 GPU" in md and "1 bản Qwen" in md and "Q" in md
