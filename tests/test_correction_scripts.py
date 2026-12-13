"""Script kiểm vị trí tô lỗi trên W&I dev, script đo thời gian sửa bài."""
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_check_essay_detects_misalignment():
    p1 = _load("check_error_highlights")
    text = "She go to school."
    good = {"orig": "go", "char_start": 4, "char_end": 6, "correction": "goes"}
    bad = {"orig": "go", "char_start": 0, "char_end": 2, "correction": "goes"}
    assert p1.check_essay(text, {"edits": [good]}) == []
    assert p1.check_essay(text, {"edits": [good, bad]}) == [bad]


def test_bench_requires_serve(monkeypatch):
    from src import config
    monkeypatch.setattr(config, "load_env", lambda *a, **k: {})
    monkeypatch.setenv("TLCN_SERVE_URL", "")
    bench = _load("bench_correct")
    with pytest.raises(SystemExit) as ex:
        bench.main([])
    assert ex.value.code == 1 or "máy phục vụ" in str(ex.value).lower()


@pytest.mark.parametrize("health,word", [(lambda: (_ for _ in ()).throw(ValueError("unknown url type: 'abc'")),
                                          "không trả lời"),
                                         (lambda: {"deberta": True, "qwen": False}, "qwen")])
def test_check_highlights_serve_checks_health_first(monkeypatch, health, word):
    from types import SimpleNamespace

    import src.config as config
    import src.diagnosis.service as svc
    p1 = _load("check_error_highlights")
    monkeypatch.setattr(config, "load_env", lambda *a, **k: {})
    called = []
    fake = SimpleNamespace(url="abc", scorer=SimpleNamespace(health=health),
                           corrector=lambda sents: called.append(1) or list(sents), chat=None)
    monkeypatch.setattr(svc, "serve_from_config", lambda cfg=None: fake)
    monkeypatch.setattr(p1, "load_dev", lambda n, seed: [{"id": "x", "text": "She go to school.", "gold": []}])
    with pytest.raises(SystemExit) as ex:
        p1.main(["--serve", "--n", "1"])
    assert "máy phục vụ" in str(ex.value).lower() and word in str(ex.value).lower() and called == []


def test_bench_summary_has_no_server_address():
    bench = _load("bench_correct")
    out = bench.summary(["a b c", "d e"], [1.0, 3.0])
    assert out == {"n": 2, "words_mean": 2.5, "seconds_mean": 2.0, "seconds_max": 3.0}   # không ghi địa chỉ tunnel
