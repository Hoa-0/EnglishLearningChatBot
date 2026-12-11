"""Fixture chung cho test API: DB tạm (kho giả 30 bài/KC), bộ chấm giả, không có máy phục vụ."""
import json
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from src import config
from src.config import load_criteria, load_edges, load_kcs
from src.db import connect, create_schema, load_graph
from src.scoring import model as scoring

CRIT = load_criteria()
KCS = [k["code"] for k in load_kcs()]
FIRST = dict(zip(CRIT, [3.5, 3.5, 3.5, 3.5, 2.5, 3.5]))      # grammar < 3 -> K3, K4, K5, K13
SECOND = dict(zip(CRIT, [3.5, 3.5, 3.5, 3.5, 2.9, 3.5]))
ESSAY = " ".join(["word"] * 160)


def h(user: str = "Lan") -> dict:
    return {"X-User": quote(user)}


def make_db(path: Path) -> Path:
    con = connect(path)
    create_schema(con)
    load_graph(con, load_kcs(), load_edges())
    rows = [(k, "fix", f"wrong {k} {i}", None, json.dumps(f"Right {k} {i}."), (0.2, 0.5, 0.8)[i % 3],
             json.dumps({"corpus": "wi", "essay_id": f"e{i}"})) for k in KCS for i in range(30)]
    con.executemany("INSERT INTO exercise(kc,type,prompt,options,answer,difficulty,source) VALUES (?,?,?,?,?,?,?)",
                    rows)
    con.commit()
    con.close()
    return path


@pytest.fixture
def scores_queue():
    """Điểm bộ chấm giả trả lần lượt; hết thì lặp lại phần tử cuối."""
    return [FIRST, SECOND]


@pytest.fixture
def db(tmp_path, monkeypatch, scores_queue):
    path = make_db(tmp_path / "app.db")
    monkeypatch.setattr(config, "load_env", lambda *a, **k: {})      # không đọc .env thật (URL máy phục vụ)
    monkeypatch.delenv("TLCN_SERVE_URL", raising=False)

    def fake_score(text):
        return dict(scores_queue.pop(0) if len(scores_queue) > 1 else scores_queue[0])
    fake = SimpleNamespace(score=fake_score, goal_thresholds={c: 3.0 for c in CRIT})
    monkeypatch.setattr(scoring, "get_scorer", lambda: fake)
    return path


@pytest.fixture
def app(db):
    from server.main import create_app
    return create_app(str(db))


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def con(db):
    c = connect(db)
    yield c
    c.close()
