"""Ngữ cảnh người học tổng hợp (trang /tutor): không đáp án bài đang chờ, không tên người học."""
import json

import pytest

from src import journey
from src.bkt.store import save_diagnosis
from src.chat.context import learner_context, learner_context_text
from src.config import load_criteria, load_edges, load_kcs, load_settings
from src.db import connect, create_schema, load_graph

CRIT = load_criteria()
KCS = [k["code"] for k in load_kcs()]
SCORES = dict(zip(CRIT, [3.5, 3.5, 3.5, 3.5, 2.5, 3.5]))
NAME = "Nguyễn Thị Lan"


@pytest.fixture
def con(tmp_path):
    c = connect(tmp_path / "t.db")
    create_schema(c)
    load_graph(c, load_kcs(), load_edges())
    c.executemany("INSERT INTO exercise(kc,type,prompt,options,answer,difficulty,source) VALUES (?,?,?,?,?,?,?)",
                  [(k, "fix", f"wrong sentence {k} {i}", None, json.dumps(f"Secretanswer{k}x{i}."), 0.5, "{}")
                   for k in KCS if k != "K12" for i in range(12)])
    c.commit()
    return c


def test_learner_context_no_answer_no_user(con):
    edits = [{"orig": "go", "correction": "goes", "kc": "K4"}, {"orig": "a", "correction": "the", "kc": "K5"}]
    save_diagnosis(con, NAME, "She go to school. " * 30, SCORES, prompt="p")
    s = journey.start_stage(con, NAME, settings=load_settings())
    pending = s.current()["exercise"]
    ctx = learner_context(con, NAME, load_settings(), edits=edits)
    text = learner_context_text(ctx, 6000)
    assert ctx["has_essay"] and ctx["pending"]["prompt"] == pending["prompt"]
    assert json.loads(json.dumps(pending["answer"])) in ctx["answer_keys"]
    assert pending["answer"] not in text and "Secretanswer" not in text and NAME not in text and "Lan" not in text
    assert "1. go → goes" in text and pending["prompt"] in text
    assert len(ctx["weakest"]) >= 3


def test_learner_context_no_essay(con):
    ctx = learner_context(con, NAME, load_settings())
    assert not ctx["has_essay"] and ctx["answer_keys"] == []
    assert "chưa có bài viết" in learner_context_text(ctx, 6000)


def test_learner_context_truncates(con):
    save_diagnosis(con, NAME, "She go to school. " * 30, SCORES, prompt="p")
    ctx = learner_context(con, NAME, load_settings(), edits=[{"orig": "go", "correction": "goes", "kc": "K4"}] * 12)
    assert len(learner_context_text(ctx, 200)) <= 200
