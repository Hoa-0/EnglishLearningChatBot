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
    with pytest.raises(RuntimeError, match="Không gọi được"):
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
