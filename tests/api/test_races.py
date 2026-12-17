"""Yêu cầu chồng nhau (hai tab, bấm lại khi đang chấm) và máy phục vụ hỏng giữa chừng."""
import json
import threading
from types import SimpleNamespace

from server.deps import get_serve
from src import journey
from src.bank.answers import right_answer
from src.db import connect
from tests.api.conftest import ESSAY, SECOND, h


def _parallel(fn, n):
    out, barrier = [], threading.Barrier(n)

    def run():
        barrier.wait()
        out.append(fn())
    ts = [threading.Thread(target=run) for _ in range(n)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return out


def test_concurrent_submit_records_one_attempt(client, con):
    client.post("/api/essays", json={"text": ESSAY, "prompt": "p"}, headers=h())
    client.post("/api/journey/stages", headers=h())
    for _ in range(3):                                     # lặp vài lần vì tranh chấp không phải lần nào cũng lộ
        q = client.get("/api/journey/current", headers=h()).json()["question"]
        codes = _parallel(lambda: client.post("/api/journey/submit", json={"exercise_id": q["exercise_id"],
                                                                         "answer": "x"}, headers=h()).status_code, 6)
        assert sorted(codes).count(200) == 1, codes
        n = con.execute("SELECT COUNT(*) FROM attempt WHERE step = ?", (q["step"],)).fetchone()[0]
        assert n == 1
        client.post("/api/journey/next", headers=h())


def test_checkpoint_saved_meanwhile_returns_409(client, db, app, monkeypatch):
    """Người học nộp lại bài kiểm tra trong lúc lần nộp trước đang chấm: lần sau phải 409, không 500."""
    client.post("/api/essays", json={"text": ESSAY, "prompt": "p"}, headers=h())
    c = connect(db)
    s = journey.start_stage(c, "Lan")
    while (cur := s.current()) is not None:
        s.submit(right_answer(cur["exercise"]))
        s.next()

    from src.scoring import model as scoring

    def score_and_race(text):                             # trong lúc "chấm", lần nộp khác đã lưu bài kiểm tra
        journey.save_checkpoint(connect(db), "Lan", ESSAY, SECOND, "khác")
        return dict(SECOND)
    monkeypatch.setattr(scoring, "get_scorer", lambda: SimpleNamespace(score=score_and_race))
    r = client.post("/api/essays", json={"text": ESSAY, "prompt": "p2"}, headers=h())
    assert r.status_code == 409 and r.json()["detail"]
    assert c.execute("SELECT COUNT(*) FROM essay WHERE path_id IS NOT NULL").fetchone()[0] == 1


def test_unique_checkpoint_per_stage(con):
    con.execute("INSERT INTO path(id, user_id, status, step, k, seed, state) VALUES ('u-1','u','done',10,10,0,'{}')")
    con.execute("INSERT INTO essay(user_id, text, path_id) VALUES ('u', 'a', 'u-1')")
    con.commit()
    import sqlite3
    import pytest
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO essay(user_id, text, path_id) VALUES ('u', 'b', 'u-1')")


def test_serve_scoring_failure_skips_diagnosis(client, app):
    calls = []

    def boom(*a, **k):
        raise RuntimeError("timeout")

    def corrector(sents):
        calls.append(1)
        raise RuntimeError("timeout")
    app.dependency_overrides[get_serve] = lambda: SimpleNamespace(url="http://x", scorer=SimpleNamespace(score=boom),
                                                                  corrector=corrector, chat=None)
    r = client.post("/api/essays", json={"text": ESSAY, "prompt": "p"}, headers=h())
    assert r.status_code == 201 and r.json()["serve_error"] and calls == []
