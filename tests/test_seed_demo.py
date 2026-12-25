"""Hồ sơ mẫu chạy qua hệ thống thật (seed_demo) và công cụ xóa hồ sơ (purge_users)."""
import csv
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.bkt.store import save_diagnosis  # noqa: E402
from src.chat import store as chat_store  # noqa: E402
from src.config import load_criteria, load_edges, load_kcs, load_settings  # noqa: E402
from src.db import connect, create_schema, load_graph  # noqa: E402
from src.kc.graph import SkillGraph  # noqa: E402
from src import journey  # noqa: E402
from src.bank.answers import right_answer  # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


purge_users = _load("purge_users")
seed_demo = _load("seed_demo")
CRIT = load_criteria()
KCS = [k["code"] for k in load_kcs()]


def make_db(path):
    con = connect(path)
    create_schema(con)
    load_graph(con, load_kcs(), load_edges())
    rows = [(k, "fix", f"wrong {k} {i}", None, json.dumps(f"Right {k} {i}."), (0.2, 0.5, 0.8)[i % 3],
             json.dumps({"corpus": "test"})) for k in KCS for i in range(30)]
    con.executemany("INSERT INTO exercise(kc,type,prompt,options,answer,difficulty,source) VALUES (?,?,?,?,?,?,?)", rows)
    con.commit()
    return con


def fake_scorer():
    def score(text):
        h = hashlib.sha256(text.encode()).digest()
        return {c: round(2.0 + (h[i] % 20) / 10, 2) for i, c in enumerate(CRIT)}
    return SimpleNamespace(score=score)


def essays_csv(path, n=12):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["text_id_kaggle", "full_text", "prompt", "Overall"])
        for i in range(n):
            w.writerow([f"id{i}", " ".join([f"w{i}"] * (160 + i)), f"Prompt {i % 5}", 3.0 if i % 2 else 3.5])
        w.writerow(["short", "too short", "P", 3.0])
    return path


def run_seed(tmp_path, name, seed=0, stages=2):
    con = make_db(tmp_path / f"{name}.db")
    out = seed_demo.seed(con, "Hồ sơ mẫu", stages=stages, seed=seed, scorer=fake_scorer(), graph=SkillGraph(),
                         cfg=load_settings(), essays_csv=essays_csv(tmp_path / f"{name}.csv"))
    return con, out


def test_seed_is_deterministic(tmp_path):
    a_con, a = run_seed(tmp_path, "a")
    b_con, b = run_seed(tmp_path, "b")
    assert a["correct"] == b["correct"] and a["scores"] == b["scores"] and a["stages"] == b["stages"] == 2
    assert len(a["correct"]) == 20 and len(a["scores"]) == 3
    assert a_con.execute("SELECT demo FROM profile WHERE user_id = 'Hồ sơ mẫu'").fetchone()[0] == 1
    assert journey.phase(a_con, "Hồ sơ mẫu") == "ready"
    st = journey.stages(a_con, "Hồ sơ mẫu")
    assert len(st) == 2 and all(s["checkpoint_essay_id"] for s in st)
    words = [r[0] for r in a_con.execute("SELECT word_count FROM essay ORDER BY id")]
    assert all(150 <= w <= 250 for w in words)
    prompts = [r[0] for r in a_con.execute("SELECT prompt FROM essay ORDER BY id")]
    assert len(set(prompts)) == 3                                   # mỗi bài một đề khác


def test_seed_other_seed_differs(tmp_path):
    _, a = run_seed(tmp_path, "a", seed=0)
    _, b = run_seed(tmp_path, "b", seed=1)
    assert a["scores"] != b["scores"] or a["correct"] != b["correct"]


def test_seed_refuses_main_db():
    with pytest.raises(SystemExit):
        seed_demo.main(["--db", str(ROOT / "data" / "app.db")])


def _fill_user(con, user):
    save_diagnosis(con, user, "x " * 160, {c: 2.5 for c in CRIT})
    s = journey.start_stage(con, user)
    cur = s.current()
    s.submit(right_answer(cur["exercise"]))
    chat_store.add_message(con, user, "path", "user", "hint", "Gợi ý?", path_id=s.path_id, step=1)
    con.execute("INSERT INTO profile(user_id, demo) VALUES (?, 0)", (user,))
    con.commit()


def test_purge_only_target_users(tmp_path):
    con = make_db(tmp_path / "p.db")
    for u in ("Thành", "Trung", "Lan"):
        _fill_user(con, u)
    n_ex = con.execute("SELECT COUNT(*) FROM exercise").fetchone()[0]
    counts = purge_users.count(con, ["Thành", "Trung"])
    assert counts["essay"] == 2 and counts["attempt"] == 2 and counts["path"] == 2 and counts["chat"] == 2
    assert counts["mastery"] == 28 and counts["profile"] == 2
    done = purge_users.purge(con, ["Thành", "Trung"])
    assert done == counts
    for t in ("essay", "attempt", "mastery", "path", "chat", "profile"):
        users = {r[0] for r in con.execute(f"SELECT DISTINCT user_id FROM {t}")}
        assert users == {"Lan"}, t
    assert con.execute("SELECT COUNT(*) FROM exercise").fetchone()[0] == n_ex
    assert journey.phase(con, "Lan") == "reviewing"


def test_seed_demo_serve_failure_exits_cleanly(tmp_path):
    con = make_db(tmp_path / "s.db")
    calls = []

    def corrector(sents):
        calls.append(1)
        if len(calls) >= 2:
            raise RuntimeError("timeout")
        return list(sents)
    with pytest.raises(SystemExit) as ex:
        seed_demo.seed(con, "Hồ sơ mẫu", stages=1, seed=0, scorer=fake_scorer(), graph=SkillGraph(),
                       cfg=load_settings(), corrector=corrector, essays_csv=essays_csv(tmp_path / "e.csv"))
    assert "máy phục vụ" in str(ex.value).lower()


def test_seed_serve_requires_qwen_loaded(tmp_path, monkeypatch):
    import src.diagnosis.service as svc
    db = tmp_path / "d.db"
    make_db(db).close()
    fake = SimpleNamespace(url="http://x", scorer=SimpleNamespace(health=lambda: {"deberta": True, "qwen": False}),
                           corrector=None, chat=None)
    monkeypatch.setattr(svc, "serve_from_config", lambda cfg=None: fake)
    with pytest.raises(SystemExit) as ex:
        seed_demo.main(["--db", str(db), "--serve"])
    assert "qwen" in str(ex.value).lower()


def test_seed_multi_day_progress(tmp_path):
    con, out = run_seed(tmp_path, "m", stages=3)   # như README; 2 chặng chưa KC nào đủ 3 câu đúng để vào lịch ôn
    u = "Hồ sơ mẫu"
    g = con.execute("SELECT status, level_low FROM learner_profile WHERE user_id = ? AND skill = 'grammar'",
                    (u,)).fetchone()
    assert g["status"] == "done" and g["level_low"]
    days = {r[0] for r in con.execute("SELECT DISTINCT substr(at, 1, 10) FROM mastery_history WHERE user_id = ?", (u,))}
    assert len(days) >= 3
    kinds = {r[0] for r in con.execute("SELECT DISTINCT kind FROM attempt WHERE user_id = ?", (u,))}
    assert {"placement", "path", "review"} <= kinds
    assert out["placement"]["n"] == 16 and out["reviews"] >= 1
    from src import clock
    assert clock._FAKE is None                                     # đồng hồ thật được trả lại sau khi seed


def test_seed_demo_creates_vocab_activity(tmp_path):
    from src.vocab.examples import build_examples
    from tests.vocab_helpers import load_words
    con = make_db(tmp_path / "v.db")
    load_words(con)
    build_examples(con, load_settings())
    out = seed_demo.seed(con, "Hồ sơ mẫu", stages=2, seed=0, scorer=fake_scorer(), graph=SkillGraph(),
                         cfg=load_settings(), essays_csv=essays_csv(tmp_path / "v.csv"))
    u = "Hồ sơ mẫu"
    for t in ("vocab_card", "vocab_attempt", "vocab_mastery"):
        assert con.execute(f"SELECT COUNT(*) FROM {t} WHERE user_id = ?", (u,)).fetchone()[0] > 0, t
    assert out["vocab"]["sessions"] == 2
    days = {r[0] for r in con.execute("SELECT DISTINCT substr(updated_at, 1, 10) FROM vocab_card WHERE user_id = ?", (u,))}
    assert len(days) >= 2                                          # ôn thẻ vào những ngày sau
