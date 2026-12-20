"""Nhật ký thời gian phản hồi: mỗi request /api ghi đường dẫn mẫu, phương thức, mã trạng thái, mili giây."""
from tests.api.conftest import h


def test_api_request_logs_route_template_and_duration(client, con):
    client.get("/api/reading/levels", headers=h())
    client.get("/api/reading/passages/khong-co", headers=h())
    rows = con.execute("SELECT route, method, status, ms FROM api_timing ORDER BY id").fetchall()
    got = {(r["route"], r["status"]) for r in rows}
    assert ("/api/reading/levels", 200) in got
    assert ("/api/reading/passages/{rid}", 404) in got                 # đường dẫn mẫu, không lộ id cụ thể
    assert all(r["method"] == "GET" and r["ms"] >= 0 for r in rows)


def test_non_api_paths_not_logged(client, con):
    client.get("/khong-phai-api")
    assert con.execute("SELECT COUNT(*) FROM api_timing WHERE route NOT LIKE '/api%'").fetchone()[0] == 0
