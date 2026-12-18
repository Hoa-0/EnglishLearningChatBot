import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.config import load_criteria
from src.diagnosis.remote import HttpCorrector, HttpScorer

CRIT = load_criteria()
KEY = "secret"


class _Handler(BaseHTTPRequestHandler):
    """Giả lập notebooks/model_serve.ipynb: /correct, /score, /health; /secure/* đòi X-API-Key."""

    def _send(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _route(self):
        path = self.path
        if path.startswith("/secure"):
            if self.headers.get("X-API-Key") != KEY:
                return None, 401
            path = path[len("/secure"):]
        return path, 200

    def do_GET(self):                                    # noqa: N802 — tên do http.server quy định
        path, code = self._route()
        if code != 200:
            return self._send(code, {"detail": "sai khóa"})
        if path == "/health":
            return self._send(200, {"deberta": True, "qwen": True})
        self._send(404, {})

    def do_POST(self):                                   # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        path, code = self._route()
        if code != 200:
            return self._send(code, {"detail": "sai khóa"})
        if path == "/correct":
            return self._send(200, {"corrected": [s.replace(" go ", " goes ") for s in body["sentences"]]})
        if path == "/score":
            return self._send(200, {"scores": [{c: 2.5 + i for c in CRIT} for i, _ in enumerate(body["texts"])],
                                    "goal_thresholds": {c: 3.0 for c in CRIT}})
        self._send(404, {})

    def log_message(self, *a):
        pass


@pytest.fixture
def server():
    srv = HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_http_corrector_round_trip(server):
    c = HttpCorrector(server)
    assert c(["He go home.", "It is fine."]) == ["He goes home.", "It is fine."]


def test_http_corrector_trailing_slash_and_empty(server):
    assert HttpCorrector(server + "/")([]) == []


def test_http_corrector_length_mismatch_raises(server, monkeypatch):
    c = HttpCorrector(server)
    monkeypatch.setattr(c, "_call", lambda path, payload=None: {"corrected": ["only one"]})
    with pytest.raises(RuntimeError, match="số câu"):
        c(["a.", "b."])


def test_http_corrector_unreachable_raises_clear_error():
    with pytest.raises(RuntimeError, match="Không gọi được"):
        HttpCorrector("http://127.0.0.1:9", timeout=2)(["x."])


def test_http_scorer_returns_all_criteria_and_thresholds(server):
    s = HttpScorer(server)
    out = s.score_batch(["bài một", "bài hai"])
    assert [o[CRIT[0]] for o in out] == [2.5, 3.5] and set(out[0]) == set(CRIT)
    assert s.goal_thresholds == {c: 3.0 for c in CRIT}
    with pytest.raises(ValueError):
        s.score("  ")


def test_api_key_header_and_health(server):
    assert HttpScorer(server + "/secure", api_key=KEY).health() == {"deberta": True, "qwen": True}
    with pytest.raises(RuntimeError, match="HTTP 401"):
        HttpCorrector(server + "/secure", api_key="sai")(["He go home."])


def test_diagnose_essay_lowers_only_the_kc_with_errors(server, monkeypatch):
    """Tiêu chí demo MR1: hai KC cùng tiêu chí (K3, K4 thuộc grammar) có mastery ban đầu khác nhau khi bài
    sai nhiều một loại (ở đây: hòa hợp chủ–vị, K4)."""
    from src.diagnosis import service
    monkeypatch.setattr(service, "kc_precision", lambda cfg=None: {"K4": 0.75, "K3": 0.71})
    text = " ".join(["Every day he go to school and they go home late."] * 4
                    + ["She likes the city because it is quiet."] * 4)
    scores = {c: 3.0 for c in CRIT}
    r = service.diagnose_essay(text, scores, HttpCorrector(server))
    assert r["counts"].get("K4", 0) >= 4 and "K4" in r["adjusted"]
    assert r["mastery_deberta"]["K3"] == r["mastery_deberta"]["K4"]           # DeBERTa: cùng tiêu chí, như nhau
    assert r["mastery"]["K4"] < r["mastery"]["K3"] == r["mastery_deberta"]["K3"]


def test_serve_from_config_reads_env(monkeypatch):
    from src.diagnosis.service import serve_from_config
    monkeypatch.delenv("TLCN_SERVE_URL", raising=False)
    assert serve_from_config({"serve": {"url": ""}}) is None
    monkeypatch.setenv("TLCN_SERVE_URL", "http://x.example")
    monkeypatch.setenv("TLCN_SERVE_KEY", "k")
    s = serve_from_config({"serve": {"url": "", "timeout": 5}})
    assert s.url == "http://x.example" and s.corrector.headers["X-API-Key"] == "k"


# --- lỗi phản hồi của máy phục vụ (HttpChat) ------------------------------------------------
class _Resp:
    def __init__(self, data: bytes):
        self.data = data

    def read(self):
        return self.data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _fake_urlopen(monkeypatch, result):
    import urllib.request

    def fake(req, timeout=None):
        if isinstance(result, BaseException):
            raise result
        return _Resp(result)
    monkeypatch.setattr(urllib.request, "urlopen", fake)


def _chat():
    from src.diagnosis.remote import HttpChat
    return HttpChat("http://serve.test", timeout=1)


MSGS = [{"role": "user", "content": "hi"}]


def test_http_error_detail_in_message(monkeypatch):
    import io
    import urllib.error
    err = urllib.error.HTTPError("http://serve.test/chat", 503, "Service Unavailable", {},
                                 io.BytesIO(json.dumps({"detail": "Qwen không được nạp"}).encode()))
    _fake_urlopen(monkeypatch, err)
    with pytest.raises(RuntimeError) as e:
        _chat()(MSGS)
    assert "503" in str(e.value) and "Qwen không được nạp" in str(e.value)


def test_invalid_json_raises_runtime(monkeypatch):
    _fake_urlopen(monkeypatch, b"<html>not json")
    with pytest.raises(RuntimeError):
        _chat()(MSGS)


def test_non_utf8_raises_runtime(monkeypatch):
    _fake_urlopen(monkeypatch, b"\xff\xfe\x00bad")
    with pytest.raises(RuntimeError):
        _chat()(MSGS)


def test_timeout_raises_runtime(monkeypatch):
    import socket
    _fake_urlopen(monkeypatch, socket.timeout("timed out"))
    with pytest.raises(RuntimeError):
        _chat()(MSGS)


def test_chat_strips_think(monkeypatch):
    _fake_urlopen(monkeypatch, json.dumps({"reply": "<think>x\ny</think>\nĐáp"}).encode())
    assert _chat()(MSGS) == "Đáp"


def test_errors_never_contain_server_host(monkeypatch):
    """Thông báo lỗi được chép nguyên cho người học (đóng vai, nộp bài): không được lộ địa chỉ máy phục vụ."""
    import urllib.error
    import urllib.request

    from src.diagnosis.remote import HttpChat
    c = HttpChat("https://secret-host.trycloudflare.com", timeout=1)

    def down(*a, **k):
        raise urllib.error.URLError("timed out")
    monkeypatch.setattr(urllib.request, "urlopen", down)
    with pytest.raises(RuntimeError) as e:
        c([{"role": "user", "content": "hi"}])
    assert "secret-host" not in str(e.value) and "https://" not in str(e.value) and "/chat" in str(e.value)
